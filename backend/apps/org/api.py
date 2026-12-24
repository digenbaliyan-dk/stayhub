"""
Guest house (property) screens: list, detail, add a guest house, add rooms.

    GET   /api/properties/                    guest houses in the user's scope, with room totals
    POST  /api/properties/                    add a guest house (head office and above)
    GET   /api/properties/<id>/               one guest house with its room types and room status counts
    PATCH /api/properties/<id>/               edit; L4 may edit contact details, L2 everything
    GET   /api/properties/<id>/rooms/         every room of the guest house
    POST  /api/properties/<id>/add_rooms/     add a run of rooms, e.g. 201 to 210 as Deluxe

Single rooms are edited at /api/masters/rooms/room/<id>/ (same access rules).
"""

from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Sum
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.api import ScopedModelViewSet
from apps.core.models import Level
from apps.core.scoping import can_create_model, locked_fields, scope_queryset
from apps.system.activity import record
from apps.rooms.models import BlockFloor, PropertyRoomCategory, Room, RoomCategory, RoomStatus, refresh_inventory

from .models import Cluster, OrgUnit, Property


class PropertySerializer(serializers.ModelSerializer):
    code = serializers.CharField(source="org_unit.code", required=False, max_length=30,
                                 help_text="Unit code, e.g. TRH-binsar. Made from the short name if left empty.")
    cluster_name = serializers.CharField(source="cluster.org_unit.name", read_only=True)
    district_name = serializers.CharField(source="district.name", read_only=True, default=None)
    rooms_total = serializers.IntegerField(read_only=True, default=0)
    beds_total = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Property
        fields = [
            "id", "code", "name", "short_name", "cluster", "cluster_name", "district", "district_name",
            "address", "latitude", "longitude", "phone", "email", "gstin", "check_in_time", "check_out_time",
            "open_for_booking", "seasonal_closure", "description", "is_active", "rooms_total", "beds_total",
        ]

    def validate_cluster(self, cluster):
        user = self.context["request"].user
        if not scope_queryset(Cluster.objects.filter(pk=cluster.pk), user).exists():
            raise serializers.ValidationError("That cluster is outside your part of the organisation.")
        return cluster

    def validate(self, attrs):
        unit = attrs.pop("org_unit", {})
        if self.instance is None:
            short = attrs.get("short_name", "").strip().lower().replace(" ", "-")
            code = (unit.get("code") or f"TRH-{short}").strip().replace(" ", "-")
            if OrgUnit.objects.filter(code__iexact=code).exists():
                raise serializers.ValidationError({"code": f"The code {code} is already used."})
            attrs["_code"] = code
        elif unit.get("code") and unit["code"] != self.instance.org_unit.code:
            raise serializers.ValidationError({"code": "A guest house's code cannot change once created."})
        return attrs

    @transaction.atomic
    def create(self, data):
        code = data.pop("_code")
        cluster = data["cluster"]
        unit = OrgUnit.objects.create(code=code, name=data["name"], level=Level.PROPERTY, parent=cluster.org_unit)
        return Property.objects.create(org_unit=unit, **data)


class AddRoomsSerializer(serializers.Serializer):
    room_category = serializers.PrimaryKeyRelatedField(queryset=RoomCategory.objects.filter(is_active=True))
    first_room_no = serializers.IntegerField(min_value=1, max_value=99999, help_text="e.g. 201")
    how_many = serializers.IntegerField(min_value=1, max_value=100)
    beds = serializers.IntegerField(min_value=1, max_value=60, required=False,
                                    help_text="Beds per room. Default: the room type's occupancy.")
    block = serializers.PrimaryKeyRelatedField(queryset=BlockFloor.objects.all(), required=False, allow_null=True)


def with_totals(qs):
    return qs.annotate(
        rooms_total=Count("rooms", filter=Q(rooms__is_active=True) & ~Q(rooms__category__sold_per_bed=True)),
        beds_total=Sum("rooms__beds", filter=Q(rooms__is_active=True)),
    )


class PropertyViewSet(ScopedModelViewSet):
    queryset = Property.objects.select_related("cluster__org_unit", "district", "org_unit").order_by("name")
    serializer_class = PropertySerializer
    filterset_fields = ["cluster", "district", "is_active", "open_for_booking"]
    search_fields = ["name", "short_name", "org_unit__code", "phone"]
    ordering_fields = ["name", "short_name", "cluster"]

    def get_queryset(self):
        return with_totals(super().get_queryset())

    def retrieve(self, request, *args, **kwargs):
        prop = self.get_object()
        data = self.get_serializer(prop).data
        data["room_types"] = [
            {"id": p.id, "room_category": p.room_category_id, "code": p.room_category.code,
             "name": p.room_category.name, "short_name": p.room_category.short_name, "count": p.count,
             "sold_per_bed": p.room_category.sold_per_bed, "sell_online": p.sell_online}
            for p in PropertyRoomCategory.objects.filter(property=prop, is_active=True)
            .select_related("room_category").order_by("room_category__display_order")
        ]
        data["rooms_by_status"] = list(
            Room.objects.filter(property=prop, is_active=True)
            .values("status__code", "status__name", "status__colour").annotate(rooms=Count("id"))
            .order_by("status__code")
        )
        data["locked_fields"] = sorted(locked_fields(request.user, Property))
        data["can_add_rooms"] = can_create_model(request.user, Room)
        return Response(data)

    @extend_schema(responses=None)
    @action(detail=True, methods=["get"])
    def rooms(self, request, pk=None):
        prop = self.get_object()
        rows = (Room.objects.filter(property=prop).select_related("category", "status", "block")
                .order_by("-is_active", "category__display_order", "room_no"))
        return Response([
            {"id": r.id, "room_no": r.room_no, "category": r.category_id, "category_name": r.category.short_name,
             "beds": r.beds, "block": r.block_id, "block_name": str(r.block) if r.block_id else None,
             "status": r.status_id, "status_name": r.status.name if r.status_id else None,
             "status_colour": r.status.colour if r.status_id else None, "is_accessible": r.is_accessible,
             "is_smoking": r.is_smoking, "is_active": r.is_active}
            for r in rows
        ])

    @extend_schema(request=AddRoomsSerializer, responses=None)
    @action(detail=True, methods=["post"], serializer_class=AddRoomsSerializer, permission_classes=[IsAuthenticated])
    def add_rooms(self, request, pk=None):
        """Add a run of rooms with consecutive numbers, e.g. 201 to 210."""
        prop = self.get_object()
        if not can_create_model(request.user, Room):
            raise PermissionDenied("Your role may not add rooms.")
        s = AddRoomsSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        cat, block = d["room_category"], d.get("block")
        if block and block.property_id != prop.id:
            raise serializers.ValidationError({"block": "That block belongs to another guest house."})
        numbers = [str(d["first_room_no"] + i) for i in range(d["how_many"])]
        taken = sorted(Room.objects.filter(property=prop, room_no__in=numbers).values_list("room_no", flat=True),
                       key=int)
        if taken:
            raise serializers.ValidationError(
                {"first_room_no": f"These room numbers already exist: {', '.join(taken)}."})
        beds = d.get("beds") or cat.max_occupancy
        vacant = RoomStatus.objects.filter(code="VC").first()
        try:
            with transaction.atomic():
                Room.objects.bulk_create([
                    Room(property=prop, room_no=n, category=cat, beds=beds, block=block, status=vacant,
                         created_by=request.user, updated_by=request.user)
                    for n in numbers
                ])
                refresh_inventory(prop.id)
                record(f"{prop.name}: {len(numbers)} {cat.short_name} rooms added, {numbers[0]} to {numbers[-1]}",
                       "Guest houses")
        except IntegrityError:
            raise serializers.ValidationError({"first_room_no": "Some of these room numbers already exist."})
        return Response({"added": len(numbers), "room_nos": numbers}, status=status.HTTP_201_CREATED)
