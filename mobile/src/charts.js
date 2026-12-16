// charts.js — Simple SVG line charts for ALPHA mobile app
import React from "react";
import { View, StyleSheet } from "react-native";
import Svg, { Polyline, Circle, Line } from "react-native-svg";

export function LineChart({ data, color = "#5ee6ff", height = 120, width = 300 }) {
  if (!data || data.length < 2) {
    return <View style={[s.container, { height, width }]} />;
  }

  const max = Math.max(...data);
  const min = Math.min(...data);
  const range = max - min || 1;
  const padding = 10;
  const chartWidth = width - padding * 2;
  const chartHeight = height - padding * 2;

  const points = data.map((value, index) => {
    const x = padding + (index / (data.length - 1)) * chartWidth;
    const y = height - padding - ((value - min) / range) * chartHeight;
    return `${x},${y}`;
  }).join(" ");

  const lastPoint = data[data.length - 1];
  const lastX = padding + chartWidth;
  const lastY = height - padding - ((lastPoint - min) / range) * chartHeight;

  return (
    <View style={[s.container, { height, width }]}>
      <Svg width={width} height={height}>
        {/* Grid lines */}
        <Line x1={padding} y1={height - padding} x2={width - padding} y2={height - padding} stroke="#22304a" strokeWidth={1} />
        <Line x1={padding} y1={padding} x2={width - padding} y2={padding} stroke="#22304a" strokeWidth={1} />

        {/* Chart line */}
        <Polyline points={points} fill="none" stroke={color} strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" />

        {/* Last point indicator */}
        <Circle cx={lastX} cy={lastY} r={4} fill={color} />
      </Svg>
    </View>
  );
}

export function BarChart({ data, color = "#34e0a1", height = 120, width = 300 }) {
  if (!data || data.length === 0) {
    return <View style={[s.container, { height, width }]} />;
  }

  const max = Math.max(...data);
  const padding = 10;
  const chartWidth = width - padding * 2;
  const chartHeight = height - padding * 2;
  const barWidth = (chartWidth / data.length) * 0.7;
  const gap = (chartWidth / data.length) * 0.3;

  const bars = data.map((value, index) => {
    const barHeight = (value / max) * chartHeight;
    const x = padding + index * (barWidth + gap) + gap / 2;
    const y = height - padding - barHeight;
    return <rect key={index} x={x} y={y} width={barWidth} height={barHeight} fill={color} rx={2} />;
  });

  return (
    <View style={[s.container, { height, width }]}>
      <Svg width={width} height={height}>
        {bars}
      </Svg>
    </View>
  );
}

const s = StyleSheet.create({
  container: {
    backgroundColor: "#161b22",
    borderRadius: 12,
    borderWidth: 1,
    borderColor: "#22304a",
  },
});
