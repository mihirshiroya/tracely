export default {
  optimizeDeps: {
    include: [
      "echarts/core",
      "echarts/charts",
      "echarts/components",
      "echarts/renderers",
      "react",
      "react-dom/client",
      "react-router-dom",
      "@tanstack/react-query",
    ],
  },
  cacheDir: "/tmp/tracely-vite",
  server: {
    proxy: {
      "/api": { target: "http://api:8000", rewrite: (p: string) => p.slice(4) },
    },
  },
};
