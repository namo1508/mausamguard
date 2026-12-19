/**
 * MausamGuard interactive 24-hour forecast chart module (Chart.js 4.x).
 * Supports three views: Temp & Dew Point, Visibility, and Fog Risk Score.
 */
(function () {
    "use strict";

    let chartInstance = null;

    const COLORS = {
        cyan: "#22d3ee",
        cyanArea: "rgba(34, 211, 238, 0.14)",
        blue: "#60a5fa",
        low: "#22c55e",
        moderate: "#f59e0b",
        high: "#ef4444",
        unavailable: "#64748b",
        grid: "rgba(148, 163, 184, 0.1)",
        tick: "#7f93ad",
        tooltipBg: "#0b1322",
        tooltipBorder: "rgba(148, 163, 184, 0.25)",
    };

    function formatHourLabel(isoString) {
        if (typeof isoString !== "string") return "—";
        const match = isoString.match(/T(\d{2}):(\d{2})/);
        if (!match) return isoString;
        const hour24 = Number(match[1]);
        const minute = match[2];
        const period = hour24 >= 12 ? "PM" : "AM";
        const hour12 = hour24 % 12 || 12;
        return minute === "00" ? `${hour12} ${period}` : `${hour12}:${minute} ${period}`;
    }

    function riskColor(risk) {
        switch (String(risk || "").toUpperCase()) {
            case "LOW":
                return COLORS.low;
            case "MODERATE":
                return COLORS.moderate;
            case "HIGH":
                return COLORS.high;
            default:
                return COLORS.unavailable;
        }
    }

    function isFiniteNumber(value) {
        return typeof value === "number" && Number.isFinite(value);
    }

    // Minimal inline plugin to render horizontal dashed threshold reference lines.
    const thresholdLinesPlugin = {
        id: "thresholdLines",
        afterDatasetsDraw(chart, _args, pluginOptions) {
            const lines = pluginOptions && pluginOptions.lines;
            if (!Array.isArray(lines) || !lines.length) return;

            const { ctx, chartArea, scales } = chart;
            const yScale = scales.y;
            if (!yScale || !chartArea) return;

            ctx.save();
            lines.forEach((line) => {
                const y = yScale.getPixelForValue(line.value);
                if (y < chartArea.top || y > chartArea.bottom) return;

                ctx.beginPath();
                ctx.setLineDash([5, 5]);
                ctx.strokeStyle = line.color;
                ctx.lineWidth = 1.25;
                ctx.moveTo(chartArea.left, y);
                ctx.lineTo(chartArea.right, y);
                ctx.stroke();

                if (line.label) {
                    ctx.setLineDash([]);
                    ctx.font = '500 10px "JetBrains Mono", monospace';
                    ctx.fillStyle = line.color;
                    ctx.textAlign = "right";
                    ctx.textBaseline = "bottom";
                    ctx.fillText(line.label, chartArea.right - 4, y - 4);
                }
            });
            ctx.restore();
        },
    };

    function setLegendSwatches(container, items) {
        container.textContent = "";
        items.forEach((item) => {
            const span = document.createElement("span");
            span.className = "legend-swatch";

            const dot = document.createElement("span");
            dot.className = "legend-dot";
            dot.style.backgroundColor = item.color;

            const text = document.createTextNode(item.label);
            span.appendChild(dot);
            span.appendChild(text);
            container.appendChild(span);
        });
    }

    function destroyChart() {
        if (chartInstance) {
            chartInstance.destroy();
            chartInstance = null;
        }
    }

    function renderChart(hourlyData, mode, elements) {
        const { canvas, fallback, caption, legend } = elements;
        if (!canvas) return;

        if (typeof window.Chart !== "function") {
            destroyChart();
            canvas.style.display = "none";
            if (fallback) fallback.hidden = false;
            return;
        }

        if (!Array.isArray(hourlyData) || hourlyData.length === 0) {
            destroyChart();
            canvas.style.display = "none";
            if (fallback) {
                fallback.textContent = "No hourly forecast entries returned for this city.";
                fallback.hidden = false;
            }
            return;
        }

        canvas.style.display = "block";
        if (fallback) fallback.hidden = true;

        const labels = hourlyData.map((item) => formatHourLabel(item.time));
        const sharedTooltip = {
            backgroundColor: COLORS.tooltipBg,
            borderColor: COLORS.tooltipBorder,
            borderWidth: 1,
            titleColor: "#eef3f9",
            bodyColor: "#cbd5e1",
            padding: 12,
            cornerRadius: 10,
            titleFont: { family: "JetBrains Mono, monospace", size: 12, weight: "600" },
            bodyFont: { family: "Inter, sans-serif", size: 12 },
            displayColors: true,
        };

        const sharedXScale = {
            grid: { display: false },
            border: { color: COLORS.grid },
            ticks: {
                color: COLORS.tick,
                font: { family: "JetBrains Mono, monospace", size: 10.5 },
                maxRotation: 0,
                autoSkipPadding: 14,
            },
        };

        let config;

        if (mode === "visibility") {
            const visValues = hourlyData.map((h) =>
                isFiniteNumber(h.visibility) ? Number((h.visibility / 1000).toFixed(2)) : null
            );
            const pointColors = hourlyData.map((h) => riskColor(h.fog_risk));

            if (caption) {
                caption.textContent =
                    "Horizontal visibility (km) — dashed lines mark the 2 km reduced and 1 km very-low fog heuristic thresholds.";
            }
            if (legend) {
                setLegendSwatches(legend, [
                    { color: COLORS.blue, label: "Visibility (km)" },
                    { color: COLORS.moderate, label: "2 km threshold" },
                    { color: COLORS.high, label: "1 km threshold" },
                ]);
            }

            config = {
                type: "line",
                data: {
                    labels,
                    datasets: [
                        {
                            label: "Visibility (km)",
                            data: visValues,
                            borderColor: COLORS.blue,
                            backgroundColor: "rgba(96, 165, 250, 0.14)",
                            borderWidth: 2.2,
                            fill: true,
                            tension: 0.32,
                            spanGaps: false,
                            pointRadius: 3.5,
                            pointHoverRadius: 6,
                            pointBackgroundColor: pointColors,
                            pointBorderColor: "#070d18",
                            pointBorderWidth: 1.5,
                        },
                    ],
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    interaction: { mode: "index", intersect: false },
                    plugins: {
                        legend: { display: false },
                        tooltip: {
                            ...sharedTooltip,
                            callbacks: {
                                label(ctx) {
                                    const value = ctx.parsed.y;
                                    const risk = hourlyData[ctx.dataIndex].fog_risk || "UNAVAILABLE";
                                    return value === null
                                        ? `Visibility: Unavailable (${risk})`
                                        : `Visibility: ${value.toFixed(1)} km · Fog: ${risk}`;
                                },
                            },
                        },
                        thresholdLines: {
                            lines: [
                                { value: 2, color: "rgba(245, 158, 11, 0.7)", label: "2 km" },
                                { value: 1, color: "rgba(239, 68, 68, 0.75)", label: "1 km" },
                            ],
                        },
                    },
                    scales: {
                        x: sharedXScale,
                        y: {
                            beginAtZero: true,
                            grid: { color: COLORS.grid },
                            border: { display: false },
                            ticks: {
                                color: COLORS.tick,
                                font: { family: "JetBrains Mono, monospace", size: 10.5 },
                                callback: (val) => `${val} km`,
                            },
                        },
                    },
                },
                plugins: [thresholdLinesPlugin],
            };
        } else if (mode === "fog") {
            const scoreValues = hourlyData.map((h) =>
                isFiniteNumber(h.fog_score) ? h.fog_score : 0
            );
            const barColors = hourlyData.map((h) => {
                if (!isFiniteNumber(h.fog_score)) return "rgba(100, 116, 139, 0.28)";
                switch (String(h.fog_risk || "").toUpperCase()) {
                    case "HIGH":
                        return "rgba(239, 68, 68, 0.82)";
                    case "MODERATE":
                        return "rgba(245, 158, 11, 0.82)";
                    default:
                        return "rgba(34, 197, 94, 0.76)";
                }
            });

            if (caption) {
                caption.textContent =
                    "Heuristic fog-risk score (0–10) per hour — 0–3 Low, 4–6 Moderate, 7–10 High.";
            }
            if (legend) {
                setLegendSwatches(legend, [
                    { color: COLORS.low, label: "Low (0–3)" },
                    { color: COLORS.moderate, label: "Moderate (4–6)" },
                    { color: COLORS.high, label: "High (7–10)" },
                ]);
            }

            config = {
                type: "bar",
                data: {
                    labels,
                    datasets: [
                        {
                            label: "Fog risk score",
                            data: scoreValues,
                            backgroundColor: barColors,
                            borderRadius: 6,
                            borderSkipped: false,
                            maxBarThickness: 28,
                        },
                    ],
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    interaction: { mode: "index", intersect: false },
                    plugins: {
                        legend: { display: false },
                        tooltip: {
                            ...sharedTooltip,
                            callbacks: {
                                label(ctx) {
                                    const entry = hourlyData[ctx.dataIndex];
                                    if (!isFiniteNumber(entry.fog_score)) {
                                        return "Fog score: Unavailable";
                                    }
                                    return `Fog score: ${entry.fog_score}/10 (${entry.fog_risk})`;
                                },
                                afterLabel(ctx) {
                                    const entry = hourlyData[ctx.dataIndex];
                                    return entry.fog_reason ? entry.fog_reason : "";
                                },
                            },
                        },
                        thresholdLines: {
                            lines: [
                                { value: 4, color: "rgba(245, 158, 11, 0.75)", label: "MOD (4)" },
                                { value: 7, color: "rgba(239, 68, 68, 0.8)", label: "HIGH (7)" },
                            ],
                        },
                    },
                    scales: {
                        x: sharedXScale,
                        y: {
                            min: 0,
                            max: 10,
                            grid: { color: COLORS.grid },
                            border: { display: false },
                            ticks: {
                                stepSize: 2,
                                color: COLORS.tick,
                                font: { family: "JetBrains Mono, monospace", size: 10.5 },
                            },
                        },
                    },
                },
                plugins: [thresholdLinesPlugin],
            };
        } else {
            // Default: Temperature & Dew Point
            const tempValues = hourlyData.map((h) =>
                isFiniteNumber(h.temperature) ? h.temperature : null
            );
            const dewValues = hourlyData.map((h) =>
                isFiniteNumber(h.dew_point) ? h.dew_point : null
            );

            if (caption) {
                caption.textContent =
                    "Temperature vs. dew point (°C) — narrower gaps indicate higher condensation and fog potential.";
            }
            if (legend) {
                setLegendSwatches(legend, [
                    { color: COLORS.cyan, label: "Temperature (°C)" },
                    { color: COLORS.blue, label: "Dew point (°C)" },
                ]);
            }

            config = {
                type: "line",
                data: {
                    labels,
                    datasets: [
                        {
                            label: "Temperature (°C)",
                            data: tempValues,
                            borderColor: COLORS.cyan,
                            backgroundColor: COLORS.cyanArea,
                            borderWidth: 2.3,
                            fill: true,
                            tension: 0.34,
                            spanGaps: false,
                            pointRadius: 2.8,
                            pointHoverRadius: 5.5,
                            pointBackgroundColor: COLORS.cyan,
                            pointBorderColor: "#070d18",
                            pointBorderWidth: 1.4,
                        },
                        {
                            label: "Dew point (°C)",
                            data: dewValues,
                            borderColor: COLORS.blue,
                            borderDash: [5, 4],
                            borderWidth: 2,
                            fill: false,
                            tension: 0.34,
                            spanGaps: false,
                            pointRadius: 2,
                            pointHoverRadius: 5,
                            pointBackgroundColor: COLORS.blue,
                        },
                    ],
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    interaction: { mode: "index", intersect: false },
                    plugins: {
                        legend: { display: false },
                        tooltip: {
                            ...sharedTooltip,
                            callbacks: {
                                label(ctx) {
                                    const val = ctx.parsed.y;
                                    return val === null
                                        ? `${ctx.dataset.label}: Unavailable`
                                        : `${ctx.dataset.label.replace(" (°C)", "")}: ${val.toFixed(1)}°C`;
                                },
                                afterBody(items) {
                                    if (!items.length) return "";
                                    const entry = hourlyData[items[0].dataIndex];
                                    if (isFiniteNumber(entry.dew_point_spread)) {
                                        return `Spread: ${entry.dew_point_spread.toFixed(1)}°C · Fog: ${entry.fog_risk}`;
                                    }
                                    return "";
                                },
                            },
                        },
                    },
                    scales: {
                        x: sharedXScale,
                        y: {
                            grid: { color: COLORS.grid },
                            border: { display: false },
                            ticks: {
                                color: COLORS.tick,
                                font: { family: "JetBrains Mono, monospace", size: 10.5 },
                                callback: (val) => `${val}°`,
                            },
                        },
                    },
                },
            };
        }

        destroyChart();
        chartInstance = new window.Chart(canvas.getContext("2d"), config);
    }

    window.MausamCharts = Object.freeze({
        renderChart,
        destroyChart,
    });
})();
