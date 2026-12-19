/**
 * MausamGuard Dynamic Weather Scene & Particle Engine.
 *
 * Combines:
 *   1. Double-buffered photorealistic sky backdrops (assets/weather/*.jpg) with smooth cross-fades.
 *   2. GPU-only drifting atmospheric veils (clouds, fog, haze, distant lightning glow).
 *   3. Adaptive HTML5 <canvas> particles (stars, wind-angled rain/drizzle, snow, faint haze motes).
 *
 * Respects `prefers-reduced-motion: reduce` and pauses rAF on hidden tabs.
 */
(function () {
    "use strict";

    const ASSET_BASE = "./assets/weather";

    const SCENE_ASSETS = {
        clear: {
            day: `${ASSET_BASE}/clear-day.jpg`,
            night: `${ASSET_BASE}/clear-night.jpg`,
        },
        "partly-cloudy": {
            day: `${ASSET_BASE}/partly-cloudy.jpg`,
            night: `${ASSET_BASE}/partly-cloudy.jpg`,
        },
        overcast: {
            day: `${ASSET_BASE}/overcast.jpg`,
            night: `${ASSET_BASE}/overcast.jpg`,
        },
        fog: {
            day: `${ASSET_BASE}/fog.jpg`,
            night: `${ASSET_BASE}/fog.jpg`,
        },
        drizzle: {
            day: `${ASSET_BASE}/rain.jpg`,
            night: `${ASSET_BASE}/rain.jpg`,
        },
        "rain-light": {
            day: `${ASSET_BASE}/rain.jpg`,
            night: `${ASSET_BASE}/rain.jpg`,
        },
        "rain-moderate": {
            day: `${ASSET_BASE}/rain.jpg`,
            night: `${ASSET_BASE}/rain.jpg`,
        },
        "rain-heavy": {
            day: `${ASSET_BASE}/rain.jpg`,
            night: `${ASSET_BASE}/rain.jpg`,
        },
        thunderstorm: {
            day: `${ASSET_BASE}/thunderstorm.jpg`,
            night: `${ASSET_BASE}/thunderstorm.jpg`,
        },
        haze: {
            day: `${ASSET_BASE}/haze.jpg`,
            night: `${ASSET_BASE}/haze.jpg`,
        },
        snow: {
            day: `${ASSET_BASE}/fog.jpg`,
            night: `${ASSET_BASE}/fog.jpg`,
        },
        fallback: {
            day: null,
            night: null,
        },
    };

    const VALID_SCENES = new Set(Object.keys(SCENE_ASSETS));

    let stageEl = null;
    let backdropA = null;
    let backdropB = null;
    let activeSlot = "a";
    let currentAssetUrl = null;
    let canvasEl = null;
    let ctx = null;
    let rafId = null;
    let lastTimestamp = 0;
    let particles = [];
    let activeMode = "none"; // none | stars | rain | snow | haze
    let activeWind = 6;
    let activeIntensity = "none";
    let width = 0;
    let height = 0;
    let dpr = 1;
    let prefersReducedMotion = false;
    let motionQuery = null;

    function isMobileViewport() {
        return window.innerWidth < 640;
    }

    function stopLoop() {
        if (rafId !== null) {
            window.cancelAnimationFrame(rafId);
            rafId = null;
        }
    }

    function clearCanvas() {
        if (!ctx || !canvasEl) return;
        ctx.clearRect(0, 0, width, height);
    }

    function resizeCanvas() {
        if (!canvasEl) return;
        dpr = Math.min(window.devicePixelRatio || 1, 2);
        width = window.innerWidth;
        height = window.innerHeight;
        canvasEl.width = Math.round(width * dpr);
        canvasEl.height = Math.round(height * dpr);
        if (ctx) {
            ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        }
        rebuildParticles();
    }

    function rebuildParticles() {
        particles = [];
        if (activeMode === "none" || !width || !height) {
            clearCanvas();
            return;
        }

        const mobile = isMobileViewport();

        if (activeMode === "stars") {
            const count = mobile ? 45 : 90;
            for (let i = 0; i < count; i++) {
                particles.push({
                    x: Math.random() * width,
                    y: Math.random() * (height * 0.72),
                    r: 0.6 + Math.random() * 1.4,
                    alpha: 0.25 + Math.random() * 0.6,
                    phase: Math.random() * Math.PI * 2,
                    speed: 0.5 + Math.random() * 1.2,
                });
            }
        } else if (activeMode === "rain") {
            let baseCount = 120;
            let speedBase = 540;
            let lenBase = 16;
            let opacityBase = 0.28;

            if (activeIntensity === "light") {
                baseCount = mobile ? 55 : 105;
                speedBase = 480;
                lenBase = 14;
                opacityBase = 0.24;
            } else if (activeIntensity === "moderate") {
                baseCount = mobile ? 85 : 175;
                speedBase = 640;
                lenBase = 20;
                opacityBase = 0.34;
            } else if (activeIntensity === "heavy") {
                baseCount = mobile ? 120 : 250;
                speedBase = 820;
                lenBase = 26;
                opacityBase = 0.42;
            }

            // Gentle slant influenced by actual wind speed (capped for natural feel)
            const clampedWind = Math.max(0, Math.min(45, Number(activeWind) || 0));
            const driftX = 35 + clampedWind * 4.5;

            for (let i = 0; i < baseCount; i++) {
                const depth = 0.65 + Math.random() * 0.7;
                particles.push({
                    x: Math.random() * (width + 200) - 100,
                    y: Math.random() * height,
                    len: lenBase * depth,
                    vx: driftX * depth,
                    vy: speedBase * depth,
                    alpha: opacityBase * (0.55 + Math.random() * 0.65),
                    width: activeIntensity === "heavy" ? 1.15 : 0.9,
                });
            }
        } else if (activeMode === "snow") {
            const count = mobile ? 45 : 95;
            for (let i = 0; i < count; i++) {
                particles.push({
                    x: Math.random() * width,
                    y: Math.random() * height,
                    r: 1.2 + Math.random() * 2.4,
                    vy: 28 + Math.random() * 38,
                    drift: (Math.random() - 0.5) * 16,
                    phase: Math.random() * Math.PI * 2,
                    alpha: 0.35 + Math.random() * 0.45,
                });
            }
        } else if (activeMode === "haze") {
            const count = mobile ? 20 : 40;
            for (let i = 0; i < count; i++) {
                particles.push({
                    x: Math.random() * width,
                    y: Math.random() * height,
                    r: 0.9 + Math.random() * 1.8,
                    vx: 6 + Math.random() * 10,
                    vy: (Math.random() - 0.5) * 4,
                    alpha: 0.08 + Math.random() * 0.14,
                });
            }
        }
    }

    function drawStaticStars() {
        if (!ctx || activeMode !== "stars") return;
        clearCanvas();
        particles.forEach((star) => {
            ctx.beginPath();
            ctx.arc(star.x, star.y, star.r, 0, Math.PI * 2);
            ctx.fillStyle = `rgba(224, 238, 255, ${star.alpha})`;
            ctx.fill();
        });
    }

    function step(timestamp) {
        if (document.visibilityState === "hidden" || prefersReducedMotion || activeMode === "none") {
            stopLoop();
            return;
        }

        const dt = lastTimestamp ? Math.min(0.05, (timestamp - lastTimestamp) / 1000) : 0.016;
        lastTimestamp = timestamp;

        clearCanvas();

        if (activeMode === "stars") {
            const t = timestamp * 0.001;
            particles.forEach((star) => {
                const twinkle = 0.65 + 0.35 * Math.sin(t * star.speed + star.phase);
                ctx.beginPath();
                ctx.arc(star.x, star.y, star.r, 0, Math.PI * 2);
                ctx.fillStyle = `rgba(226, 240, 255, ${(star.alpha * twinkle).toFixed(3)})`;
                ctx.fill();
            });
        } else if (activeMode === "rain") {
            ctx.lineCap = "round";
            particles.forEach((drop) => {
                drop.x += drop.vx * dt;
                drop.y += drop.vy * dt;

                if (drop.y > height + 30 || drop.x > width + 120) {
                    drop.y = -30 - Math.random() * 60;
                    drop.x = Math.random() * (width + 200) - 150;
                }

                const norm = drop.len / Math.hypot(drop.vx, drop.vy);
                const x2 = drop.x - drop.vx * norm;
                const y2 = drop.y - drop.vy * norm;

                ctx.beginPath();
                ctx.strokeStyle = `rgba(204, 224, 245, ${drop.alpha.toFixed(3)})`;
                ctx.lineWidth = drop.width;
                ctx.moveTo(drop.x, drop.y);
                ctx.lineTo(x2, y2);
                ctx.stroke();
            });
        } else if (activeMode === "snow") {
            const t = timestamp * 0.001;
            particles.forEach((flake) => {
                flake.y += flake.vy * dt;
                flake.x += (flake.drift + Math.sin(t + flake.phase) * 14) * dt;
                if (flake.y > height + 10) {
                    flake.y = -10;
                    flake.x = Math.random() * width;
                }
                if (flake.x > width + 10) flake.x = -10;
                if (flake.x < -10) flake.x = width + 10;

                ctx.beginPath();
                ctx.arc(flake.x, flake.y, flake.r, 0, Math.PI * 2);
                ctx.fillStyle = `rgba(232, 242, 255, ${flake.alpha.toFixed(3)})`;
                ctx.fill();
            });
        } else if (activeMode === "haze") {
            particles.forEach((mote) => {
                mote.x += mote.vx * dt;
                mote.y += mote.vy * dt;
                if (mote.x > width + 12) mote.x = -12;
                if (mote.y > height + 12) mote.y = -12;
                if (mote.y < -12) mote.y = height + 12;

                ctx.beginPath();
                ctx.arc(mote.x, mote.y, mote.r, 0, Math.PI * 2);
                ctx.fillStyle = `rgba(222, 206, 182, ${mote.alpha.toFixed(3)})`;
                ctx.fill();
            });
        }

        rafId = window.requestAnimationFrame(step);
    }

    function startLoopIfEligible() {
        stopLoop();
        if (activeMode === "none") {
            clearCanvas();
            return;
        }
        if (prefersReducedMotion) {
            if (activeMode === "stars") drawStaticStars();
            else clearCanvas();
            return;
        }
        if (document.visibilityState === "hidden") return;
        lastTimestamp = 0;
        rafId = window.requestAnimationFrame(step);
    }

    function swapBackdrop(url) {
        if (!backdropA || !backdropB) return;

        if (!url) {
            backdropA.classList.remove("is-visible", "is-drifting");
            backdropB.classList.remove("is-visible", "is-drifting");
            currentAssetUrl = null;
            return;
        }

        if (url === currentAssetUrl) {
            return;
        }

        const incoming = activeSlot === "a" ? backdropB : backdropA;
        const outgoing = activeSlot === "a" ? backdropA : backdropB;
        const targetSlot = activeSlot === "a" ? "b" : "a";

        const img = new Image();
        img.onload = () => {
            incoming.style.backgroundImage = `url("${url}")`;
            // Trigger clean cross-fade on next frame
            window.requestAnimationFrame(() => {
                incoming.classList.add("is-visible", "is-drifting");
                outgoing.classList.remove("is-visible");
                activeSlot = targetSlot;
                currentAssetUrl = url;
            });
        };
        img.onerror = () => {
            // Graceful fallback to CSS atmospheric gradient if image asset fails to load
            incoming.classList.remove("is-visible", "is-drifting");
            currentAssetUrl = null;
        };
        img.src = url;
    }

    function applyScene(options = {}) {
        if (!stageEl) return;

        const rawScene = String(options.conditionKey || "fallback").toLowerCase();
        const scene = VALID_SCENES.has(rawScene) ? rawScene : "fallback";
        const period = options.isDay === true ? "day" : options.isDay === false ? "night" : "night";
        const intensity = String(options.rainIntensity || "none").toLowerCase();

        stageEl.dataset.scene = scene;
        stageEl.dataset.period = period;
        document.body.dataset.weatherScene = scene;
        document.body.dataset.weatherPeriod = period;

        const assetEntry = SCENE_ASSETS[scene] || SCENE_ASSETS.fallback;
        const nextUrl = assetEntry[period] || assetEntry.day || assetEntry.night;
        swapBackdrop(nextUrl);

        // Configure canvas particle layer
        activeWind = options.windSpeed != null ? Number(options.windSpeed) : 6;
        if (scene === "drizzle") {
            activeMode = "rain";
            activeIntensity = intensity === "heavy" ? "moderate" : "light";
        } else if (scene === "rain-light") {
            activeMode = "rain";
            activeIntensity = "light";
        } else if (scene === "rain-moderate") {
            activeMode = "rain";
            activeIntensity = "moderate";
        } else if (scene === "rain-heavy") {
            activeMode = "rain";
            activeIntensity = "heavy";
        } else if (scene === "thunderstorm") {
            activeMode = "rain";
            activeIntensity = intensity === "heavy" ? "heavy" : "moderate";
        } else if (scene === "snow") {
            activeMode = "snow";
            activeIntensity = intensity;
        } else if (scene === "haze") {
            activeMode = "haze";
            activeIntensity = "light";
        } else if ((scene === "clear" || scene === "partly-cloudy") && period === "night") {
            activeMode = "stars";
            activeIntensity = "none";
        } else {
            activeMode = "none";
            activeIntensity = "none";
        }

        rebuildParticles();
        startLoopIfEligible();
    }

    function init() {
        stageEl = document.getElementById("weatherStage");
        backdropA = document.getElementById("stageBackdropA");
        backdropB = document.getElementById("stageBackdropB");
        canvasEl = document.getElementById("weatherCanvas");

        if (!stageEl || !canvasEl) return;
        ctx = canvasEl.getContext("2d");

        if (window.matchMedia) {
            motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
            prefersReducedMotion = motionQuery.matches;
            const onMotionChange = (event) => {
                prefersReducedMotion = event.matches;
                startLoopIfEligible();
            };
            if (motionQuery.addEventListener) {
                motionQuery.addEventListener("change", onMotionChange);
            }
        }

        window.addEventListener("resize", resizeCanvas, { passive: true });
        document.addEventListener("visibilitychange", () => {
            if (document.visibilityState === "hidden") stopLoop();
            else startLoopIfEligible();
        });

        resizeCanvas();
        applyScene({ conditionKey: "fallback", isDay: false });
    }

    window.MausamScene = Object.freeze({
        init,
        applyScene,
    });
})();
