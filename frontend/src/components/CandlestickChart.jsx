import { useEffect, useRef } from "react";
import { createChart } from "lightweight-charts";
import { useTheme } from "../context/ThemeContext";

export default function CandlestickChart({ candles, height = 240 }) {
  const containerRef = useRef(null);
  const { dark } = useTheme();

  useEffect(() => {
    if (!containerRef.current || !candles?.length) return;

    const text = dark ? "#9ca3af" : "#6b7280";
    const grid = dark ? "#1f2937" : "#f1f5f9";

    const chart = createChart(containerRef.current, {
      width: containerRef.current.clientWidth,
      height,
      layout: { background: { color: "transparent" }, textColor: text, fontSize: 11 },
      grid: { vertLines: { color: grid }, horzLines: { color: grid } },
      rightPriceScale: { borderColor: grid },
      timeScale: { borderColor: grid, timeVisible: false },
      crosshair: { mode: 0 },
    });

    const series = chart.addCandlestickSeries({
      upColor: "#16a34a",
      downColor: "#dc2626",
      borderUpColor: "#16a34a",
      borderDownColor: "#dc2626",
      wickUpColor: "#16a34a",
      wickDownColor: "#dc2626",
    });
    series.setData(candles);
    chart.timeScale().fitContent();

    const onResize = () => chart.applyOptions({ width: containerRef.current.clientWidth });
    window.addEventListener("resize", onResize);

    return () => {
      window.removeEventListener("resize", onResize);
      chart.remove();
    };
  }, [candles, dark, height]);

  return <div ref={containerRef} className="w-full" />;
}
