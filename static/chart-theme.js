/* 统一 ECharts 主题：与 static/app.css 色板对齐 */
(function () {
  if (typeof echarts === "undefined") return;

  var axisLine = { lineStyle: { color: "#e2e8f0" } };
  var axisLabel = { color: "#64748b" };
  var splitLine = { lineStyle: { color: "#f1f5f9" } };

  echarts.registerTheme("ashare", {
    color: ["#1d4ed8", "#0e9f6e", "#d9a21b", "#e05252", "#0f766e", "#ea580c", "#334155"],
    backgroundColor: "transparent",
    textStyle: {
      fontFamily: '"Segoe UI","PingFang SC","Microsoft YaHei","Noto Sans SC",sans-serif',
      color: "#0f172a",
    },
    title: {
      textStyle: { color: "#0f172a", fontWeight: 700 },
      subtextStyle: { color: "#64748b" },
    },
    legend: {
      textStyle: { color: "#475569" },
    },
    tooltip: {
      backgroundColor: "rgba(15,23,42,0.92)",
      borderWidth: 0,
      textStyle: { color: "#f8fafc", fontSize: 12 },
      extraCssText: "border-radius:10px;backdrop-filter:blur(6px);",
    },
    categoryAxis: {
      axisLine: axisLine,
      axisTick: { show: false },
      axisLabel: axisLabel,
      splitLine: { show: false },
    },
    valueAxis: {
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: "#94a3b8" },
      splitLine: splitLine,
    },
    dataZoom: {
      borderColor: "#e2e8f0",
      fillerColor: "rgba(29,78,216,0.12)",
      handleStyle: { color: "#1d4ed8" },
      textStyle: { color: "#64748b", fontSize: 10 },
      dataBackground: {
        lineStyle: { color: "#cbd5e1" },
        areaStyle: { color: "#e2e8f0" },
      },
    },
  });

  window.AShareChart = {
    theme: "ashare",
    colors: {
      up: "#e05252",
      down: "#0e9f6e",
      mid: "#d9a21b",
      blue: "#1d4ed8",
      ink: "#0f172a",
      muted: "#64748b",
      line: "#e2e8f0",
    },
    init: function (el, opts) {
      return echarts.init(el, "ashare", opts || undefined);
    },
  };
})();
