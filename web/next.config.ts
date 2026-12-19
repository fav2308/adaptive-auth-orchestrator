import type { NextConfig } from "next";

const config: NextConfig = {
  // A self-contained server for the container image (`node server.js`).
  output: "standalone",
  poweredByHeader: false,
  reactStrictMode: true,
};

export default config;
