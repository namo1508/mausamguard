/**
 * MausamGuard frontend configuration.
 *
 * By default, requests target the local FastAPI backend on port 8001.
 * When deploying with AWS API Gateway later, set `window.MAUSAMGUARD_API_BASE`
 * before loading app.js or update DEFAULT_API_BASE below.
 */
(function () {
    "use strict";

    const DEFAULT_API_BASE = "https://mausamguard-api.onrender.com";
    const configuredBase =
        typeof window.MAUSAMGUARD_API_BASE === "string" &&
        window.MAUSAMGUARD_API_BASE.trim()
            ? window.MAUSAMGUARD_API_BASE.trim().replace(/\/+$/, "")
            : DEFAULT_API_BASE;

    window.MAUSAMGUARD_CONFIG = Object.freeze({
        API_BASE_URL: configuredBase,
        IS_LOCAL_API:
            configuredBase.includes("127.0.0.1") ||
            configuredBase.includes("localhost"),
        REQUEST_TIMEOUT_MS: 12000,
        DEFAULT_CITY: "Bhopal",
        QUICK_CITIES: [
            "Bhopal",
            "Delhi",
            "Lucknow",
            "Jaipur",
            "Amritsar",
            "Varanasi",
        ],
        DEFAULT_ADVISORY_DISCLAIMER:
            "These precautions are rule-based estimates derived from forecast data, not official IMD warnings or a guarantee of safe travel.",
        DEFAULT_WINDOW_DISCLAIMER:
            "A comparatively lower estimated fog-risk window is not a guarantee of safe road conditions. Local fog, traffic, and road visibility can change rapidly.",
    });
})();
