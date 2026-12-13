import type { NextConfig } from "next";

// StayHub's dashboard is a signed-in app that loads its data from the Django API
// in the browser, so it does not use Cache Components / prerendered data.
const nextConfig: NextConfig = {
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
