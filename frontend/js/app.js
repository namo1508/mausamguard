/**
 * MausamGuard main frontend application controller.
 *
 * Security & Reliability Guarantees:
 * - Strictly uses safe DOM APIs (textContent / createElement / createElementNS).
 * - Never leaves stale weather data visible after an unsuccessful search.
 * - Cancels superseded requests via AbortController and enforces a fetch timeout.
 * - Atmospheric scene engine driven strictly by Open-Meteo WMO codes & day/night flags.
 * - Preview fixtures (`?preview=<scene>`) are strictly isolated and prominently badged.
 */
(function () {
    "use strict";

    const CFG = window.MAUSAMGUARD_CONFIG;
    const CHARTS = window.MausamCharts;
    const SCENE = window.MausamScene;
    const TEST_SCENES = window.MausamTestScenes;

    const SVG_NS = "http://www.w3.org/2000/svg";

    const state = {
        activeCity: CFG.DEFAULT_CITY,
        lastReport: null,
        chartMode: "temp",
        abortController: null,
        requestCounter: 0,
        previewKey: null,
    };

    const el = {};

    function cacheElements() {
        const ids = [
            "previewBanner",
            "previewSwitcher",
            "apiStatusPill",
            "apiStatusLabel",
            "menuToggle",
            "mobileNav",
            "searchForm",
            "cityInput",
            "clearCityBtn",
            "searchBtn",
            "quickCityList",
            "statusBanner",
            "statusMessage",
            "loadingView",
            "statePanel",
            "stateTitle",
            "stateDescription",
            "retryBtn",
            "resetBhopalBtn",
            "dashboard",
            "cityName",
            "locationMeta",
            "conditionLabel",
            "periodBadge",
            "conditionBasis",
            "weatherEmblem",
            "updatedAt",
            "temperature",
            "feelsLike",
            "minTemp",
            "maxTemp",
            "humidity",
            "windSpeed",
            "visibility",
            "visibilitySub",
            "dewPoint",
            "dewSpreadSub",
            "cloudCover",
            "precipitation",
            "precipitationSub",
            "dataCompletenessNote",
            "fogDigestCard",
            "fogDigestLabel",
            "fogGaugeFill",
            "fogGaugeScore",
            "fogGaugeMax",
            "fogDigestReason",
            "coldDigestCard",
            "coldDigestLabel",
            "coldDigestBadge",
            "coldDigestReason",
            "coldDigestMinTemp",
            "fogDetailCard",
            "fogRiskBadge",
            "fogScoreText",
            "fogProgressBar",
            "fogScoreBarFill",
            "fogFactorList",
            "fogDetailReason",
            "coldDetailCard",
            "coldRiskBadge",
            "coldMinTempValue",
            "coldRulerMarker",
            "coldCurrentTemp",
            "coldFeelsLike",
            "coldMaxTemp",
            "coldDetailReason",
            "coldThresholdContext",
            "hourlyChart",
            "chartFallback",
            "chartCaption",
            "chartLegendNote",
            "hourlyCount",
            "hourlyTimeline",
            "advisoryList",
            "advisoryDisclaimer",
            "windowRange",
            "windowRiskBadge",
            "windowDuration",
            "windowAvgScore",
            "windowAvgVis",
            "riskRibbon",
            "ribbonAxis",
            "windowNote",
            "windowDisclaimer",
            "footerSourceMeta",
            "footerEndpoint",
        ];
        ids.forEach((id) => {
            el[id] = document.getElementById(id);
        });
    }

    // ------------------------------------------------------------------
    // Formatting helpers (IST-safe & null-safe)
    // ------------------------------------------------------------------

    function isFiniteNumber(value) {
        return typeof value === "number" && Number.isFinite(value);
    }

    function normalizeRisk(risk) {
        const upper = String(risk || "").toUpperCase();
        if (upper === "LOW" || upper === "MODERATE" || upper === "HIGH") {
            return upper.toLowerCase();
        }
        return "unavailable";
    }

    function displayRisk(risk) {
        const upper = String(risk || "").toUpperCase();
        if (upper === "LOW" || upper === "MODERATE" || upper === "HIGH") {
            return upper;
        }
        return "UNAVAILABLE";
    }

    function fmtTemp(value, digits = 1) {
        return isFiniteNumber(value) ? `${value.toFixed(digits)}°C` : "N/A";
    }

    function fmtHumidity(value) {
        return isFiniteNumber(value) ? `${Math.round(value)}%` : "N/A";
    }

    function fmtWind(value) {
        return isFiniteNumber(value) ? `${value.toFixed(1)} km/h` : "N/A";
    }

    function fmtVisibilityKm(metres) {
        if (!isFiniteNumber(metres)) return "N/A";
        return `${(metres / 1000).toFixed(1)} km`;
    }

    function fmtCloudCover(value) {
        return isFiniteNumber(value) ? `${Math.round(value)}%` : "N/A";
    }

    function fmtPrecipitation(value, unit) {
        if (!isFiniteNumber(value)) return "N/A";
        return `${value.toFixed(1)} ${unit || "mm"}`;
    }

    function fmtIntervalLabel(seconds) {
        if (!isFiniteNumber(seconds) || seconds <= 0) return "Preceding interval sum";
        const mins = Math.round(seconds / 60);
        if (mins === 60) return "Preceding 1-hour sum";
        return `Preceding ${mins}-min sum`;
    }

    const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

    function parseIsoLocal(iso) {
        if (typeof iso !== "string") return null;
        const m = iso.match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/);
        if (!m) return null;
        return {
            year: Number(m[1]),
            month: Number(m[2]),
            day: Number(m[3]),
            hour: Number(m[4]),
            minute: m[5],
        };
    }

    function formatTime12(hour24, minute) {
        const period = hour24 >= 12 ? "PM" : "AM";
        const hour12 = hour24 % 12 || 12;
        return `${String(hour12).padStart(2, "0")}:${minute} ${period}`;
    }

    function formatShortTime(iso) {
        const p = parseIsoLocal(iso);
        return p ? formatTime12(p.hour, p.minute) : "—";
    }

    function formatDateTimeIst(iso) {
        const p = parseIsoLocal(iso);
        if (!p) return "Unavailable";
        return `${p.day} ${MONTHS[p.month - 1] || ""}, ${formatTime12(p.hour, p.minute)} IST`;
    }

    function formatDayLabel(iso) {
        const p = parseIsoLocal(iso);
        return p ? `${p.day} ${MONTHS[p.month - 1] || ""}` : "";
    }

    function addOneHourInfo(iso) {
        const p = parseIsoLocal(iso);
        if (!p) return { time: "—", day: "" };
        const d = new Date(Date.UTC(p.year, p.month - 1, p.day, p.hour + 1, Number(p.minute)));
        return {
            time: formatTime12(d.getUTCHours(), String(d.getUTCMinutes()).padStart(2, "0")),
            day: `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()] || ""}`,
        };
    }

    // ------------------------------------------------------------------
    // Safe minimal SVG weather emblems
    // ------------------------------------------------------------------

    function svgEl(tag, attrs = {}) {
        const node = document.createElementNS(SVG_NS, tag);
        Object.entries(attrs).forEach(([key, val]) => node.setAttribute(key, String(val)));
        return node;
    }

    function renderWeatherEmblem(conditionKey, isDay) {
        el.weatherEmblem.textContent = "";
        const svg = svgEl("svg", { viewBox: "0 0 64 64", fill: "none", "stroke-linecap": "round", "stroke-linejoin": "round" });
        const key = String(conditionKey || "fallback").toLowerCase();

        const cloudPath = () =>
            svgEl("path", {
                d: "M20 44h26a10 10 0 0 0 1-19.9A13 13 0 0 0 22 22a9.5 9.5 0 0 0-2 22z",
                stroke: "rgba(255,255,255,0.92)",
                "stroke-width": "2.4",
                fill: "rgba(255,255,255,0.08)",
            });

        if (key === "clear" && isDay !== false) {
            svg.appendChild(svgEl("circle", { cx: 32, cy: 32, r: 12, stroke: "#fde68a", "stroke-width": 2.4, fill: "rgba(253,230,138,0.16)" }));
            for (let i = 0; i < 8; i++) {
                const a = (i * Math.PI) / 4;
                svg.appendChild(svgEl("line", {
                    x1: (32 + Math.cos(a) * 18).toFixed(1),
                    y1: (32 + Math.sin(a) * 18).toFixed(1),
                    x2: (32 + Math.cos(a) * 23).toFixed(1),
                    y2: (32 + Math.sin(a) * 23).toFixed(1),
                    stroke: "#fde68a",
                    "stroke-width": 2.2,
                }));
            }
        } else if (key === "clear" && isDay === false) {
            svg.appendChild(svgEl("path", {
                d: "M41 39.5A14 14 0 0 1 24.5 21a14 14 0 1 0 16.5 18.5z",
                stroke: "#dbeafe",
                "stroke-width": 2.4,
                fill: "rgba(219,234,254,0.14)",
            }));
            svg.appendChild(svgEl("circle", { cx: 44, cy: 20, r: 1.5, fill: "#e0f2fe" }));
            svg.appendChild(svgEl("circle", { cx: 48, cy: 29, r: 1.1, fill: "#e0f2fe" }));
        } else if (key === "partly-cloudy") {
            if (isDay !== false) {
                svg.appendChild(svgEl("circle", { cx: 40, cy: 22, r: 8, stroke: "#fde68a", "stroke-width": 2.2, fill: "rgba(253,230,138,0.16)" }));
            } else {
                svg.appendChild(svgEl("path", { d: "M46 26a8 8 0 0 1-9.5-9.5 8 8 0 1 0 9.5 9.5z", stroke: "#dbeafe", "stroke-width": 2, fill: "rgba(219,234,254,0.14)" }));
            }
            svg.appendChild(cloudPath());
        } else if (key === "fog" || key === "haze") {
            const strokeColor = key === "haze" ? "rgba(245,222,190,0.88)" : "rgba(226,238,250,0.9)";
            svg.appendChild(svgEl("line", { x1: 14, y1: 24, x2: 50, y2: 24, stroke: strokeColor, "stroke-width": 2.6 }));
            svg.appendChild(svgEl("line", { x1: 10, y1: 32, x2: 46, y2: 32, stroke: strokeColor, "stroke-width": 2.6, opacity: 0.85 }));
            svg.appendChild(svgEl("line", { x1: 18, y1: 40, x2: 54, y2: 40, stroke: strokeColor, "stroke-width": 2.6, opacity: 0.72 }));
            svg.appendChild(svgEl("line", { x1: 14, y1: 48, x2: 42, y2: 48, stroke: strokeColor, "stroke-width": 2.4, opacity: 0.55 }));
        } else if (key === "thunderstorm") {
            svg.appendChild(cloudPath());
            svg.appendChild(svgEl("path", {
                d: "M33 41l-5 9h6l-3 9 10-12h-6l4-6",
                stroke: "#fde68a",
                "stroke-width": 2.2,
                fill: "rgba(253,230,138,0.16)",
            }));
        } else if (key.startsWith("rain") || key === "drizzle") {
            svg.appendChild(cloudPath());
            [24, 33, 42].forEach((x) => {
                svg.appendChild(svgEl("line", { x1: x, y1: 49, x2: x - 3, y2: 56, stroke: "#7dd3fc", "stroke-width": 2.2 }));
            });
        } else if (key === "snow") {
            svg.appendChild(cloudPath());
            [24, 33, 42].forEach((x, idx) => {
                svg.appendChild(svgEl("circle", { cx: x, cy: idx === 1 ? 54 : 50, r: 2, fill: "#e0f2fe" }));
            });
        } else {
            // overcast / fallback
            svg.appendChild(cloudPath());
        }

        el.weatherEmblem.appendChild(svg);
    }

    // ------------------------------------------------------------------
    // UI State helpers
    // ------------------------------------------------------------------

    function setApiStatus(stateName, label) {
        if (!el.apiStatusPill || !el.apiStatusLabel) return;
        el.apiStatusPill.dataset.state = stateName;
        el.apiStatusLabel.textContent = label;
    }

    function showStatus(message, type = "info") {
        if (!el.statusBanner || !el.statusMessage) return;
        el.statusBanner.dataset.type = type;
        el.statusMessage.textContent = message;
        el.statusBanner.hidden = false;
    }

    function setLoadingState(isLoading) {
        el.searchBtn.disabled = isLoading;
        el.searchBtn.classList.toggle("is-loading", isLoading);
        const label = el.searchBtn.querySelector(".btn-label");
        if (label) label.textContent = isLoading ? "Analyzing..." : "Analyze Weather";
    }

    function showLoadingView() {
        state.lastReport = null;
        if (CHARTS) CHARTS.destroyChart();
        el.dashboard.hidden = true;
        el.statePanel.hidden = true;
        el.loadingView.hidden = false;
    }

    function clearDashboardAndShowState(mode, title, description) {
        state.lastReport = null;
        if (CHARTS) CHARTS.destroyChart();
        if (SCENE) SCENE.applyScene({ conditionKey: "fallback", isDay: false });
        el.dashboard.hidden = true;
        el.loadingView.hidden = true;
        el.statePanel.dataset.mode = mode;
        el.stateTitle.textContent = title;
        el.stateDescription.textContent = description;
        el.retryBtn.hidden = mode === "empty";
        el.statePanel.hidden = false;
    }

    function updateQuickCityActive(cityName) {
        const target = String(cityName || "").trim().toLowerCase();
        el.quickCityList.querySelectorAll(".city-chip").forEach((chip) => {
            chip.classList.toggle("active", chip.dataset.city.toLowerCase() === target);
        });
    }

    function syncClearButton() {
        el.clearCityBtn.hidden = el.cityInput.value.length === 0;
    }

    // ------------------------------------------------------------------
    // Rendering sections
    // ------------------------------------------------------------------

    function renderOverview(data) {
        el.cityName.textContent = data.city || "Unknown city";

        const metaParts = [];
        if (data.state) metaParts.push(data.state);
        metaParts.push(data.country || "India");
        if (isFiniteNumber(data.latitude) && isFiniteNumber(data.longitude)) {
            metaParts.push(`${data.latitude.toFixed(2)}°N, ${data.longitude.toFixed(2)}°E`);
        }
        el.locationMeta.textContent = metaParts.join(" · ");

        const conditionText = data.condition_label || "Conditions unavailable";
        el.conditionLabel.textContent = conditionText;

        if (data.is_day === true) {
            el.periodBadge.textContent = "Day";
            el.periodBadge.hidden = false;
        } else if (data.is_day === false) {
            el.periodBadge.textContent = "Night";
            el.periodBadge.hidden = false;
        } else {
            el.periodBadge.hidden = true;
        }

        if (data.condition_basis) {
            el.conditionBasis.textContent = data.condition_basis;
            el.conditionBasis.hidden = false;
        } else {
            el.conditionBasis.hidden = true;
        }

        renderWeatherEmblem(data.condition_key, data.is_day);

        el.updatedAt.textContent = `Updated: ${formatDateTimeIst(data.weather_updated_at)}`;

        el.temperature.textContent = isFiniteNumber(data.temperature)
            ? data.temperature.toFixed(1)
            : "—";
        el.feelsLike.textContent = fmtTemp(data.feels_like);
        el.minTemp.textContent = fmtTemp(data.minimum_temperature);
        el.maxTemp.textContent = fmtTemp(data.maximum_temperature);

        el.humidity.textContent = fmtHumidity(data.humidity);
        el.windSpeed.textContent = fmtWind(data.wind_speed);
        el.visibility.textContent = fmtVisibilityKm(data.visibility);

        if (isFiniteNumber(data.visibility)) {
            let visText;
            if (data.visibility < 1000) visText = "Very low visibility";
            else if (data.visibility < 2000) visText = "Reduced visibility";
            else visText = "Clear horizontal range";
            if (data.visibility_source && data.visibility_source !== "Open-Meteo") {
                const isMetar = data.visibility_source.startsWith("NOAA METAR");
                visText = isMetar
                    ? `${visText} · Airport proxy: ${data.visibility_source}`
                    : `${visText} · ${data.visibility_source}`;
            }
            el.visibilitySub.textContent = visText;
        } else {
            el.visibilitySub.textContent = "Data unavailable";
        }

        el.dewPoint.textContent = fmtTemp(data.dew_point);
        if (isFiniteNumber(data.dew_point_spread)) {
            const isMetNorway =
                typeof data.data_source === "string" && data.data_source.includes("MET Norway");
            let dewTag = "";
            if (data.dew_point_status === "derived") {
                dewTag = " (derived)";
            } else if (data.dew_point_status === "forecast" && isMetNorway) {
                dewTag = " · MET Norway forecast";
            }
            el.dewSpreadSub.textContent = `Spread: ${data.dew_point_spread.toFixed(1)}°C${dewTag}`;
        } else {
            el.dewSpreadSub.textContent = "Spread: N/A";
        }

        el.cloudCover.textContent = fmtCloudCover(data.cloud_cover);
        el.precipitation.textContent = fmtPrecipitation(data.precipitation, data.precipitation_unit);
        el.precipitationSub.textContent = fmtIntervalLabel(data.precipitation_interval_seconds);

        if (data.fog_data_complete === false && Array.isArray(data.fog_missing_factors) && data.fog_missing_factors.length > 0) {
            const sourceName = data.data_source || "the weather provider";
            el.dataCompletenessNote.textContent =
                `Partial atmospheric data from ${sourceName} (${data.fog_missing_factors.join(", ")} unavailable). ` +
                "Risk estimates use only available readings — no placeholder values are fabricated.";
            el.dataCompletenessNote.hidden = false;
        } else {
            el.dataCompletenessNote.hidden = true;
        }
    }

    function renderFogIntelligence(data) {
        const riskKey = normalizeRisk(data.fog_risk);
        const riskText = displayRisk(data.fog_risk);
        const maxScore = isFiniteNumber(data.fog_max_score) ? data.fog_max_score : 10;
        const hasScore = isFiniteNumber(data.fog_score);
        const scorePercent = hasScore ? Math.min(100, Math.max(0, (data.fog_score / maxScore) * 100)) : 0;

        el.fogDigestCard.dataset.risk = riskKey;
        el.fogDigestLabel.textContent = riskText;
        el.fogGaugeScore.textContent = hasScore ? String(data.fog_score) : "—";
        el.fogGaugeMax.textContent = `/ ${maxScore}`;
        el.fogGaugeFill.style.strokeDashoffset = String(100 - scorePercent);
        el.fogDigestReason.textContent = data.fog_reason || "No explanation available.";

        el.fogDetailCard.dataset.risk = riskKey;
        el.fogRiskBadge.dataset.risk = riskKey;
        el.fogRiskBadge.textContent = riskText;
        el.fogScoreText.textContent = hasScore ? `${data.fog_score} / ${maxScore}` : `— / ${maxScore}`;
        el.fogScoreBarFill.style.width = `${scorePercent}%`;
        el.fogProgressBar.setAttribute("aria-valuenow", hasScore ? String(data.fog_score) : "0");
        el.fogProgressBar.setAttribute("aria-valuemax", String(maxScore));
        el.fogDetailReason.textContent = data.fog_reason || "No explanation available.";

        el.fogFactorList.textContent = "";
        const factors = Array.isArray(data.fog_factors) ? data.fog_factors : [];
        if (!factors.length) {
            const empty = document.createElement("p");
            empty.className = "factor-note";
            empty.textContent = "Detailed factor breakdown is unavailable for this response.";
            el.fogFactorList.appendChild(empty);
            return;
        }

        factors.forEach((factor) => {
            const row = document.createElement("div");
            row.className = "factor-row";

            const top = document.createElement("div");
            top.className = "factor-top";

            const name = document.createElement("span");
            name.className = "factor-name";
            name.textContent = factor.label || factor.key || "Factor";

            const reading = document.createElement("span");
            reading.className = "factor-reading";
            if (factor.available && isFiniteNumber(factor.value)) {
                reading.textContent =
                    factor.unit === "m"
                        ? `${(factor.value / 1000).toFixed(1)} km`
                        : `${factor.value}${factor.unit === "%" ? "%" : ` ${factor.unit}`}`;
            } else {
                reading.textContent = "Unavailable";
            }

            top.appendChild(name);
            top.appendChild(reading);

            const barWrap = document.createElement("div");
            barWrap.className = "factor-bar-wrap";

            const track = document.createElement("div");
            track.className = "factor-track";

            const fill = document.createElement("div");
            const pts = isFiniteNumber(factor.points) ? factor.points : 0;
            const maxPts = isFiniteNumber(factor.max_points) && factor.max_points > 0 ? factor.max_points : 1;
            let toneClass = "points-zero";
            if (pts >= maxPts) toneClass = "points-high";
            else if (pts > 0) toneClass = "points-mod";
            fill.className = `factor-fill ${toneClass}`;
            fill.style.width = `${factor.available ? Math.round((pts / maxPts) * 100) : 0}%`;

            track.appendChild(fill);

            const ptsLabel = document.createElement("span");
            ptsLabel.className = "factor-pts";
            ptsLabel.textContent = factor.available ? `+${pts} / ${maxPts}` : "N/A";

            barWrap.appendChild(track);
            barWrap.appendChild(ptsLabel);

            const note = document.createElement("span");
            note.className = "factor-note";
            note.textContent = factor.summary || "";

            row.appendChild(top);
            row.appendChild(barWrap);
            row.appendChild(note);
            el.fogFactorList.appendChild(row);
        });
    }

    function renderColdIntelligence(data) {
        const riskKey = normalizeRisk(data.cold_risk);
        const riskText = displayRisk(data.cold_risk);

        el.coldDigestCard.dataset.risk = riskKey;
        el.coldDigestLabel.textContent = riskText;
        el.coldDigestBadge.dataset.risk = riskKey;
        el.coldDigestBadge.textContent = riskText;
        el.coldDigestReason.textContent = data.cold_reason || "No explanation available.";
        el.coldDigestMinTemp.textContent = fmtTemp(data.minimum_temperature);

        el.coldDetailCard.dataset.risk = riskKey;
        el.coldRiskBadge.dataset.risk = riskKey;
        el.coldRiskBadge.textContent = riskText;
        el.coldMinTempValue.textContent = fmtTemp(data.minimum_temperature);
        el.coldCurrentTemp.textContent = fmtTemp(data.temperature);
        el.coldFeelsLike.textContent = fmtTemp(data.feels_like);
        el.coldMaxTemp.textContent = fmtTemp(data.maximum_temperature);
        el.coldDetailReason.textContent = data.cold_reason || "No explanation available.";
        el.coldThresholdContext.textContent =
            data.cold_threshold_context ||
            "Rule thresholds: <5°C HIGH, 5–10°C MODERATE, >10°C LOW.";

        document.querySelectorAll("#coldTierList .tier-row").forEach((row) => {
            row.classList.toggle("is-active", row.dataset.tier === riskKey);
        });

        if (isFiniteNumber(data.minimum_temperature)) {
            const t = data.minimum_temperature;
            const totalUnits = 3.6;
            let pos;
            if (t <= 5) {
                pos = (Math.max(0, t) / 5) * (1 / totalUnits);
            } else if (t <= 10) {
                pos = (1 / totalUnits) + ((t - 5) / 5) * (1 / totalUnits);
            } else {
                pos = (2 / totalUnits) + ((Math.min(25, t) - 10) / 15) * (1.6 / totalUnits);
            }
            el.coldRulerMarker.style.left = `${Math.min(98, Math.max(2, pos * 100))}%`;
            el.coldRulerMarker.hidden = false;
        } else {
            el.coldRulerMarker.hidden = true;
        }
    }

    function renderHourlyTimeline(hourly) {
        el.hourlyTimeline.textContent = "";
        const items = Array.isArray(hourly) ? hourly : [];
        el.hourlyCount.textContent = `(${items.length} hrs)`;

        if (!items.length) {
            const empty = document.createElement("p");
            empty.className = "timeline-hint";
            empty.textContent = "No hourly forecast data available.";
            el.hourlyTimeline.appendChild(empty);
            return;
        }

        items.forEach((hour) => {
            const riskKey = normalizeRisk(hour.fog_risk);
            const riskText = displayRisk(hour.fog_risk);

            const card = document.createElement("article");
            card.className = "hour-card";

            const top = document.createElement("div");
            top.className = "hour-card-top";
            const timeEl = document.createElement("span");
            timeEl.className = "hour-time";
            timeEl.textContent = formatShortTime(hour.time);
            const dayEl = document.createElement("span");
            dayEl.className = "hour-day";
            dayEl.textContent = formatDayLabel(hour.time);
            top.appendChild(timeEl);
            top.appendChild(dayEl);

            const tempEl = document.createElement("div");
            tempEl.className = "hour-temp";
            tempEl.textContent = fmtTemp(hour.temperature, 1);

            const condEl = document.createElement("div");
            condEl.className = "hour-cond";
            condEl.textContent = hour.condition_label || "Forecast";
            condEl.title = hour.condition_label || "";

            const stats = document.createElement("div");
            stats.className = "hour-stats";
            [
                ["Humidity", fmtHumidity(hour.humidity)],
                ["Wind", fmtWind(hour.wind_speed)],
                ["Visibility", fmtVisibilityKm(hour.visibility)],
                ["Fog score", isFiniteNumber(hour.fog_score) ? `${hour.fog_score}/10` : "N/A"],
            ].forEach(([label, value]) => {
                const row = document.createElement("div");
                row.className = "hour-stat-row";
                const l = document.createElement("span");
                l.textContent = label;
                const v = document.createElement("span");
                v.textContent = value;
                row.appendChild(l);
                row.appendChild(v);
                stats.appendChild(row);
            });

            const badge = document.createElement("span");
            badge.className = "risk-badge";
            badge.dataset.risk = riskKey;
            badge.textContent = `Fog: ${riskText}`;

            const reason = document.createElement("p");
            reason.className = "hour-reason";
            reason.textContent = hour.fog_reason || "";
            reason.title = hour.fog_reason || "";

            card.appendChild(top);
            card.appendChild(tempEl);
            card.appendChild(condEl);
            card.appendChild(stats);
            card.appendChild(badge);
            card.appendChild(reason);
            el.hourlyTimeline.appendChild(card);
        });
    }

    function renderChart() {
        const hourly = state.lastReport ? state.lastReport.hourly_forecast : [];
        if (CHARTS) {
            CHARTS.renderChart(hourly, state.chartMode, {
                canvas: el.hourlyChart,
                fallback: el.chartFallback,
                caption: el.chartCaption,
                legend: el.chartLegendNote,
            });
        }
    }

    function renderTravelAdvisory(data) {
        el.advisoryList.textContent = "";
        const advisory = data.travel_advisory || {};
        const items = Array.isArray(advisory.items) ? advisory.items : [];

        if (!items.length) {
            const p = document.createElement("p");
            p.className = "advisory-item-detail";
            p.textContent = "No specific advisory entries returned.";
            el.advisoryList.appendChild(p);
        } else {
            items.forEach((item) => {
                const card = document.createElement("div");
                card.className = "advisory-item";
                card.dataset.severity = String(item.severity || "info").toLowerCase();

                const head = document.createElement("div");
                head.className = "advisory-item-head";
                const title = document.createElement("h3");
                title.className = "advisory-item-title";
                title.textContent = item.title || "Travel guidance";
                const tag = document.createElement("span");
                tag.className = "advisory-tag";
                tag.textContent = item.category || "general";
                head.appendChild(title);
                head.appendChild(tag);

                const detail = document.createElement("p");
                detail.className = "advisory-item-detail";
                detail.textContent = item.detail || "";

                card.appendChild(head);
                card.appendChild(detail);
                el.advisoryList.appendChild(card);
            });
        }

        el.advisoryDisclaimer.textContent =
            advisory.disclaimer || CFG.DEFAULT_ADVISORY_DISCLAIMER;
    }

    function renderBestTravelWindow(data) {
        const win = data.best_travel_window || {};
        const hourly = Array.isArray(data.hourly_forecast) ? data.hourly_forecast : [];

        if (win.available) {
            const startLabel = formatShortTime(win.start_time);
            const startDay = formatDayLabel(win.start_time);
            const endInfo = addOneHourInfo(win.end_time);
            if (win.duration_hours >= 24) {
                el.windowRange.textContent = `Full 24 hrs (${startDay}, ${startLabel} → ${endInfo.day}, ${endInfo.time})`;
            } else if (startDay && endInfo.day && startDay !== endInfo.day) {
                el.windowRange.textContent = `${startLabel} (${startDay}) – ${endInfo.time} (${endInfo.day})`;
            } else {
                el.windowRange.textContent = `${startLabel} – ${endInfo.time}`;
            }
            el.windowDuration.textContent = `${win.duration_hours} ${win.duration_hours === 1 ? "hr" : "hrs"}`;
            el.windowAvgScore.textContent = isFiniteNumber(win.average_fog_score)
                ? `${win.average_fog_score.toFixed(1)}/10`
                : "N/A";
            el.windowAvgVis.textContent = isFiniteNumber(win.average_visibility_km)
                ? `${win.average_visibility_km.toFixed(1)} km`
                : "N/A";
            el.windowRiskBadge.dataset.risk = normalizeRisk(win.risk_level);
            el.windowRiskBadge.textContent = displayRisk(win.risk_level);
        } else {
            el.windowRange.textContent = "Unavailable";
            el.windowDuration.textContent = "—";
            el.windowAvgScore.textContent = "—";
            el.windowAvgVis.textContent = "—";
            el.windowRiskBadge.dataset.risk = "unavailable";
            el.windowRiskBadge.textContent = "UNAVAILABLE";
        }

        el.riskRibbon.textContent = "";
        el.ribbonAxis.textContent = "";
        if (hourly.length > 0) {
            const inWindowSet = new Set();
            if (win.available && win.start_time && win.end_time) {
                let inside = false;
                hourly.forEach((h) => {
                    if (h.time === win.start_time) inside = true;
                    if (inside) inWindowSet.add(h.time);
                    if (h.time === win.end_time) inside = false;
                });
            }
            hourly.forEach((hour) => {
                const seg = document.createElement("span");
                seg.className = "ribbon-seg";
                if (inWindowSet.has(hour.time)) seg.classList.add("in-window");
                seg.dataset.risk = normalizeRisk(hour.fog_risk);
                seg.title = `${formatShortTime(hour.time)} (${formatDayLabel(hour.time)}) · Fog: ${displayRisk(hour.fog_risk)}${isFiniteNumber(hour.fog_score) ? ` (${hour.fog_score}/10)` : ""}`;
                el.riskRibbon.appendChild(seg);
            });

            const first = document.createElement("span");
            first.textContent = formatShortTime(hourly[0].time);
            const mid = document.createElement("span");
            mid.textContent = formatShortTime(hourly[Math.floor(hourly.length / 2)].time);
            const last = document.createElement("span");
            last.textContent = formatShortTime(hourly[hourly.length - 1].time);
            el.ribbonAxis.appendChild(first);
            el.ribbonAxis.appendChild(mid);
            el.ribbonAxis.appendChild(last);
        }

        el.windowNote.textContent = win.note || "No travel window recommendation available.";
        el.windowDisclaimer.textContent = win.disclaimer || CFG.DEFAULT_WINDOW_DISCLAIMER;
    }

    function renderFooterMeta(data, isPreview) {
        if (isPreview) {
            el.footerSourceMeta.textContent = "Data source: SIMULATED TEST FIXTURE · Not live weather";
            el.footerEndpoint.textContent = "MODE: Preview Fixture";
            return;
        }
        const source = (data && data.data_source) || "Open-Meteo";
        const tz = (data && data.timezone) || "Asia/Kolkata";
        el.footerSourceMeta.textContent = `Data source: ${source} · Timezone: ${tz}`;
        el.footerEndpoint.textContent = CFG.IS_LOCAL_API ? "API: Local FastAPI" : "API: Remote Serverless";
    }

    function renderReport(data, isPreview = false) {
        state.lastReport = data;
        el.loadingView.hidden = true;
        el.statePanel.hidden = true;
        el.dashboard.hidden = false;

        if (SCENE) {
            SCENE.applyScene({
                conditionKey: data.condition_key || "fallback",
                isDay: data.is_day,
                rainIntensity: data.rain_intensity || "none",
                windSpeed: data.wind_speed,
            });
        }

        renderOverview(data);
        renderFogIntelligence(data);
        renderColdIntelligence(data);
        renderHourlyTimeline(data.hourly_forecast);
        renderTravelAdvisory(data);
        renderBestTravelWindow(data);
        renderFooterMeta(data, isPreview);
        renderChart();
    }

    // ------------------------------------------------------------------
    // Dev-only preview mode (strictly gated by `?preview=<scene>`)
    // ------------------------------------------------------------------

    function activatePreview(previewKey) {
        if (!TEST_SCENES || !TEST_SCENES.FIXTURES[previewKey]) return false;
        const fixture = TEST_SCENES.FIXTURES[previewKey];
        state.previewKey = previewKey;
        el.previewBanner.hidden = false;

        el.previewSwitcher.textContent = "";
        Object.entries(TEST_SCENES.FIXTURES).forEach(([key, entry]) => {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "preview-chip" + (key === previewKey ? " active" : "");
            btn.textContent = entry.label;
            btn.addEventListener("click", () => {
                const nextUrl = `${window.location.pathname}?preview=${encodeURIComponent(key)}`;
                window.history.replaceState({}, "", nextUrl);
                activatePreview(key);
            });
            el.previewSwitcher.appendChild(btn);
        });

        setApiStatus("preview", "Simulated preview");
        showStatus(`Simulated test fixture active: ${fixture.label} (NOT live Open-Meteo data).`, "info");
        el.cityInput.value = fixture.report.city.replace(" (Preview)", "");
        syncClearButton();
        renderReport(fixture.report, true);
        return true;
    }

    // ------------------------------------------------------------------
    // Live data fetching
    // ------------------------------------------------------------------

    async function fetchWeather(cityQuery) {
        // Searching exits preview mode so live data always takes priority
        if (state.previewKey) {
            state.previewKey = null;
            el.previewBanner.hidden = true;
            window.history.replaceState({}, "", window.location.pathname);
        }

        const city = String(cityQuery || "").trim();
        state.activeCity = city;
        updateQuickCityActive(city);

        if (!city) {
            setApiStatus("error", "Input required");
            showStatus("Please enter an Indian city name to analyze.", "error");
            clearDashboardAndShowState(
                "empty",
                "Enter an Indian city",
                "Type a complete Indian city name above (such as Bhopal, Delhi, Lucknow, or Jaipur) to fetch live weather and travel-risk intelligence."
            );
            return;
        }

        if (state.abortController) state.abortController.abort();
        const controller = new AbortController();
        state.abortController = controller;
        const requestId = ++state.requestCounter;
        const timeoutId = window.setTimeout(() => controller.abort("timeout"), CFG.REQUEST_TIMEOUT_MS);

        setLoadingState(true);
        setApiStatus("loading", "Fetching...");
        showStatus(`Fetching live weather intelligence for ${city}...`, "info");
        showLoadingView();

        try {
            const url = `${CFG.API_BASE_URL}/weather?city=${encodeURIComponent(city)}`;
            const response = await fetch(url, {
                method: "GET",
                headers: { Accept: "application/json" },
                signal: controller.signal,
            });

            let payload = null;
            try { payload = await response.json(); } catch (_err) { payload = null; }

            if (requestId !== state.requestCounter) return;

            if (!response.ok) {
                const detail =
                    (payload && typeof payload.detail === "string" && payload.detail) ||
                    `Unable to fetch weather (HTTP ${response.status}).`;
                throw new Error(detail);
            }

            if (!payload || typeof payload !== "object" || !payload.city) {
                throw new Error("Received an incomplete response from the weather API.");
            }

            renderReport(payload, false);
            updateQuickCityActive(payload.city);
            setApiStatus("live", "Live data");
            showStatus(`Showing live forecast intelligence for ${payload.city}.`, "success");
        } catch (err) {
            if (requestId !== state.requestCounter) return;
            if (err && err.name === "AbortError") {
                if (controller.signal.reason === "timeout") {
                    const msg = "The weather request timed out. Please try again in a moment.";
                    setApiStatus("error", "Timed out");
                    showStatus(msg, "error");
                    clearDashboardAndShowState("error", "Request timed out", msg);
                }
                return;
            }

            const rawMessage = err && err.message ? err.message : "Unable to load weather data.";
            const friendlyMessage =
                rawMessage === "Failed to fetch"
                    ? `Cannot reach the MausamGuard API at ${CFG.API_BASE_URL}. Confirm the local backend is running and try again.`
                    : rawMessage;

            setApiStatus("error", "Unavailable");
            showStatus(friendlyMessage, "error");
            clearDashboardAndShowState("error", "Weather data unavailable", friendlyMessage);
        } finally {
            window.clearTimeout(timeoutId);
            if (requestId === state.requestCounter) setLoadingState(false);
        }
    }

    // ------------------------------------------------------------------
    // Event wiring
    // ------------------------------------------------------------------

    function buildQuickChips() {
        el.quickCityList.textContent = "";
        CFG.QUICK_CITIES.forEach((city) => {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "city-chip";
            btn.dataset.city = city;
            btn.textContent = city;
            btn.addEventListener("click", () => {
                el.cityInput.value = city;
                syncClearButton();
                fetchWeather(city);
            });
            el.quickCityList.appendChild(btn);
        });
    }

    function closeMobileNav() {
        el.mobileNav.hidden = true;
        el.menuToggle.setAttribute("aria-expanded", "false");
    }

    function initNavigation() {
        el.menuToggle.addEventListener("click", () => {
            const isOpen = el.menuToggle.getAttribute("aria-expanded") === "true";
            el.menuToggle.setAttribute("aria-expanded", String(!isOpen));
            el.mobileNav.hidden = isOpen;
        });

        el.mobileNav.querySelectorAll("a").forEach((link) => {
            link.addEventListener("click", closeMobileNav);
        });

        document.addEventListener("keydown", (event) => {
            if (event.key === "Escape") closeMobileNav();
        });

        window.addEventListener("resize", () => {
            if (window.innerWidth > 820) closeMobileNav();
        });

        const navLinks = Array.from(document.querySelectorAll(".desktop-nav .nav-link"));
        const sections = navLinks.map((l) => document.querySelector(l.getAttribute("href"))).filter(Boolean);
        if ("IntersectionObserver" in window && sections.length > 0) {
            const observer = new IntersectionObserver(
                (entries) => {
                    const visible = entries
                        .filter((e) => e.isIntersecting)
                        .sort((a, b) => b.intersectionRatio - a.intersectionRatio);
                    if (!visible.length) return;
                    const id = `#${visible[0].target.id}`;
                    navLinks.forEach((l) => l.classList.toggle("active", l.getAttribute("href") === id));
                },
                { rootMargin: "-20% 0px -55% 0px", threshold: [0.1, 0.4, 0.7] }
            );
            sections.forEach((s) => observer.observe(s));
        }
    }

    function initChartTabs() {
        const tabs = Array.from(document.querySelectorAll("[data-chart-mode]"));
        tabs.forEach((tab) => {
            tab.addEventListener("click", () => {
                const mode = tab.dataset.chartMode;
                if (!mode || mode === state.chartMode) return;
                state.chartMode = mode;
                tabs.forEach((btn) => {
                    const active = btn === tab;
                    btn.classList.toggle("active", active);
                    btn.setAttribute("aria-selected", String(active));
                });
                renderChart();
            });
        });
    }

    function init() {
        cacheElements();
        if (SCENE) SCENE.init();
        buildQuickChips();
        initNavigation();
        initChartTabs();
        renderFooterMeta(null, false);
        syncClearButton();

        el.searchForm.addEventListener("submit", (event) => {
            event.preventDefault();
            fetchWeather(el.cityInput.value);
        });
        el.cityInput.addEventListener("input", syncClearButton);
        el.clearCityBtn.addEventListener("click", () => {
            el.cityInput.value = "";
            syncClearButton();
            el.cityInput.focus();
        });
        el.retryBtn.addEventListener("click", () => {
            fetchWeather(el.cityInput.value || state.activeCity || CFG.DEFAULT_CITY);
        });
        el.resetBhopalBtn.addEventListener("click", () => {
            el.cityInput.value = CFG.DEFAULT_CITY;
            syncClearButton();
            fetchWeather(CFG.DEFAULT_CITY);
        });

        // Strict preview check: only active when ?preview=<valid-scene> is explicitly provided
        const preview = TEST_SCENES ? TEST_SCENES.getPreviewFromUrl() : null;
        if (preview) {
            activatePreview(preview.key);
        } else {
            fetchWeather(CFG.DEFAULT_CITY);
        }
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init);
    } else {
        init();
    }
})();
