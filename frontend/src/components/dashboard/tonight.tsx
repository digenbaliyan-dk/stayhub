import { plural, type RoomsTonight } from "@/lib/dashboard";
import { cn, num } from "@/lib/utils";

const LIT = "#f6b73c";
const SHARE_WINDOWS = 10;
const MOST_ROOMS = 14; // more rooms than this of one kind do not fit on a floor

/**
 * Tonight, drawn as a guest house after dark: one floor for each kind of room, a lit window for a
 * room that is taken. A small guest house gets a window per room; otherwise a window is a tenth.
 */
export function Tonight({ rooms, occupancy, change, free, outOfOrder }: {
  rooms: RoomsTonight[]; occupancy: number; change: number; free: number; outOfOrder: number;
}) {
  const perRoom = rooms.every((r) => r.total <= MOST_ROOMS);
  const columns = perRoom ? Math.max(1, ...rooms.map((r) => r.total)) : SHARE_WINDOWS;
  return (
    <section className="relative isolate flex h-full flex-col overflow-hidden rounded-2xl bg-side text-white">
      <Hills />
      <div className="flex items-start justify-between gap-4 px-6 pt-5">
        <div>
          <h2 className="text-[15px] font-semibold">Tonight</h2>
          <p className="mt-1 text-5xl font-bold tracking-tight">{Math.round(occupancy)}%<span className="ml-2 text-lg font-medium tracking-normal text-side-ink">full</span></p>
        </div>
        <div className="pt-7 text-right text-sm leading-6 text-side-ink">
          <p><b className="text-lg text-white">{num(free)}</b> free</p>
          {Math.round(change) !== 0 && <p>{plural(Math.abs(Math.round(change)), "point")} {change > 0 ? "up" : "down"} on last week</p>}
        </div>
      </div>

      <div className="mx-auto mt-auto w-full max-w-[520px] px-4 pt-6 sm:px-6">
        <svg viewBox="0 -12 400 58" className="block w-full" aria-hidden>
          <rect x="300" y="-11" width="20" height="30" fill="#8d5a45" />
          <path d="M4 46 58 8h284l54 38z" fill="#a94f3d" />
          <path d="M4 46 58 8h284l54 38z" fill="none" stroke="#c96b55" strokeWidth="2" strokeLinejoin="round" />
        </svg>
        <div className="mx-3 bg-[#f3e6d3] px-3 pb-3 pt-1 text-ink sm:px-4">
          {rooms.map((r) => (
            <Floor key={r.name} r={r} perRoom={perRoom} columns={columns} />
          ))}
          {!rooms.length && <p className="py-6 text-center text-sm">No rooms added yet.</p>}
        </div>
        <div className="mx-1 h-2 rounded-t-sm bg-[#8b7a69]" />
      </div>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-1 bg-[#081b34] px-6 py-3 text-xs text-side-ink">
        <Key className="bg-[#f6b73c]">Taken</Key>
        <Key className="bg-[#33475f]">Free</Key>
        {outOfOrder > 0 && <Key className={BOARDED}>{num(outOfOrder)} out of order</Key>}
        {!perRoom && <span className="ml-auto">1 window = 10%</span>}
      </div>
    </section>
  );
}

const BOARDED = "bg-[repeating-linear-gradient(45deg,#b89b7a_0_3px,#8b6f52_3px_5px)]";

function Floor({ r, perRoom, columns }: { r: RoomsTonight; perRoom: boolean; columns: number }) {
  const taken = perRoom ? r.sold : r.total ? (r.sold / r.total) * SHARE_WINDOWS : 0;
  const count = perRoom ? r.total : SHARE_WINDOWS;
  const boarded = perRoom ? Math.min(r.out_of_order, Math.max(0, r.total - r.sold)) : 0;
  const name = r.name.replace(/ (Room|Bed)$/, "");
  return (
    <div
      className="flex items-center gap-3 border-b border-[#d9c5a8] py-2 last:border-0"
      title={`${r.name}: ${num(r.sold)} of ${num(r.total)} taken${r.out_of_order ? `, ${num(r.out_of_order)} out of order` : ""}`}
    >
      <div className="grid min-w-0 flex-1 gap-1 sm:gap-1.5" style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 18px))` }} aria-hidden>
        {Array.from({ length: count }, (_, i) => {
          const lit = Math.max(0, Math.min(1, taken - i));
          return (
            <span key={i} className={cn("relative h-6 overflow-hidden rounded-t-[5px] ring-1 ring-[#7c6a56]", i >= count - boarded ? BOARDED : "bg-[#33475f]")}>
              {lit > 0 && <span className="absolute inset-x-0 bottom-0" style={{ height: `${lit * 100}%`, background: LIT }} />}
              <span className="absolute inset-y-0 left-1/2 w-px bg-[#7c6a56]/60" />
            </span>
          );
        })}
      </div>
      <p className="w-[104px] shrink-0 text-right text-xs leading-tight">
        <b className="block font-semibold">{name}</b>
        <span className="text-[#5f5243]">{num(r.sold)} of {num(r.total)}</span>
      </p>
    </div>
  );
}

function Key({ className, children }: { className: string; children: React.ReactNode }) {
  return <span className="flex items-center gap-1.5"><i className={cn("h-3 w-2.5 rounded-t-[3px]", className)} />{children}</span>;
}

/** Ridge lines and snow peaks behind the house. */
function Hills() {
  return (
    <svg viewBox="0 0 500 420" preserveAspectRatio="xMidYMax slice" className="absolute inset-0 -z-10 h-full w-full" aria-hidden>
      <path d="M0 236 62 176l38 30 74-86 52 58 40-32 78 76 54-44 102 84v182H0z" fill="#16386a" />
      <path d="m174 120-22 26 14-3 8 9 11-10 12 4zM398 178l-18 15 12-1 7 7 9-7 10 1z" fill="#d5e2f2" opacity=".75" />
      <path d="M0 296c70-44 128-40 204-10s170 20 296-34v168H0z" fill="#10305a" />
    </svg>
  );
}
