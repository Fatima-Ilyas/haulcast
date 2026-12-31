import { useEffect, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { COLORS, LEVELS, ROUTE_COLORS, duration, time, worst } from "./shared";

const blend = (s) => {
  const l = Math.floor(s), f = s - l, a = COLORS[l], b = COLORS[Math.min(l + 1, 4)];
  return "#" + [1, 3, 5].map((i) => Math.round(parseInt(a.slice(i, i + 2), 16) * (1 - f) +
    parseInt(b.slice(i, i + 2), 16) * f).toString(16).padStart(2, "0")).join("");
};

const summary = (r, i) => `<b>Route ${i + 1}${i === 0 ? " (recommended)" : ""}</b><br>` +
  `${r.miles} mi, ${duration(r.hours)}<br>Worst: ${LEVELS[worst(r)]}, average risk ${r.avg_risk.toFixed(2)}<br>` +
  r.risk_miles.map((m, l) => m > 0 && `${LEVELS[l]} ${m} mi`).filter(Boolean).join(", ");

const details = (p, i) => `<b>Route ${i + 1}: ${LEVELS[p.risk]}</b><br>Mile ${p.mile}, ETA ${time(p.eta)}<br>` +
  `Wind ${p.wind} mph<br>Rain ${p.rain} in/hr<br>Snow ${p.snow} in/hr`;

// For each route, the places it can be labelled: points well away from all the other routes,
// best first. `gap` is the distance to the nearest other route, in degrees of latitude.
function labelSpots(routes) {
  if (!routes.length) return [];
  if (routes.length === 1) return [[{ at: routes[0].coords[Math.floor(routes[0].coords.length / 2)], gap: 1 }]];
  const k = Math.cos(routes[0].coords[0][0] * Math.PI / 180);
  const lines = routes.map((r) => r.coords.map(([lat, lon]) => [lon * k, lat]));
  const toSegment = ([x, y], [ax, ay], [bx, by]) => {
    const dx = bx - ax, dy = by - ay;
    const t = Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy || 1)));
    return Math.hypot(x - ax - t * dx, y - ay - t * dy);
  };
  return lines.map((line, i) => {
    const step = Math.max(1, Math.floor(line.length / 200)), spots = [];
    for (let n = 0; n < line.length; n += step) {
      let gap = Infinity;
      lines.forEach((other, j) => {
        if (j === i) return;
        for (let s = 1; s < other.length; s++) gap = Math.min(gap, toSegment(line[n], other[s - 1], other[s]));
      });
      spots.push({ at: routes[i].coords[n], gap });
    }
    spots.sort((a, b) => b.gap - a.gap);
    return spots.filter((spot) => spot.gap >= spots[0].gap / 3);
  });
}

export default function MapView({ plan, selected, onSelect, hour }) {
  const el = useRef(), map = useRef(), routeLayer = useRef(), drawn = useRef([]), heat = useRef([]), heatLayer = useRef();
  const [zoom, setZoom] = useState(4);

  useEffect(() => {
    // Extra canvas tolerance makes lines and checkpoints easier to tap.
    const m = (map.current = L.map(el.current, { renderer: L.canvas({ tolerance: 5 }) }).setView([39, -97], 4));
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { attribution: "© OpenStreetMap" }).addTo(m);
    m.createPane("heat").style.cssText = "z-index:350;filter:blur(12px);pointer-events:none";
    heatLayer.current = L.layerGroup().addTo(m);
    routeLayer.current = L.layerGroup().addTo(m);
    m.on("zoomend", () => setZoom(m.getZoom()));
    // The slider panel changes the map's height, which Leaflet doesn't notice itself.
    const observer = new ResizeObserver(() => m.invalidateSize());
    observer.observe(el.current);
    return () => { observer.disconnect(); m.remove(); };
  }, []);

  // Heat circles are created once per plan; the slider only restyles them.
  useEffect(() => {
    heatLayer.current.clearLayers();
    const renderer = L.canvas({ pane: "heat", padding: 0.5 });
    heat.current = (plan?.heat ?? []).map((c) =>
      L.circle([c.lat, c.lon], { radius: 28000, stroke: false, fillOpacity: 0, interactive: false, renderer, pane: "heat" }).addTo(heatLayer.current));
    if (plan) {
      map.current.invalidateSize();
      map.current.fitBounds(L.latLngBounds(plan.routes.flatMap((r) => r.coords)), { padding: [30, 30] });
    }
  }, [plan]);

  useEffect(() => {
    heat.current.forEach((circle, i) => {
      const level = plan.heat[i].risk[hour];
      circle.setStyle({ fillColor: blend(level), fillOpacity: 0.2 + level * 0.1 });
    });
  }, [plan, hour]);

  // Route lines, labels and checkpoints are also created once per plan.
  useEffect(() => {
    routeLayer.current.clearLayers();
    const spots = labelSpots(plan?.routes ?? []);
    drawn.current = (plan?.routes ?? []).map((r, i) => {
      const line = L.polyline(r.coords).bindTooltip(summary(r, i), { sticky: true })
        .on("click", () => onSelect(r.id)).addTo(routeLayer.current);
      const dots = r.checkpoints.map((p) => {
        const info = details(p, i);
        const dot = L.circleMarker([p.lat, p.lon], { color: "#fff", fillColor: COLORS[p.risk] })
          .bindTooltip(info).bindPopup(info).addTo(routeLayer.current);
        // Show the popup or the hover tooltip, never both.
        dot.on("popupopen", () => dot.closeTooltip());
        dot.on("tooltipopen", () => dot.isPopupOpen() && dot.closeTooltip());
        return dot;
      });
      const label = L.tooltip({ permanent: true, direction: "center", className: `route-label route-${i + 1}` })
        .setLatLng(spots[i][0].at).setContent(`Route ${i + 1}`).addTo(routeLayer.current);
      return { id: r.id, color: ROUTE_COLORS[i], line, dots, label, spots: spots[i] };
    });
  }, [plan, onSelect]);

  // Selecting or zooming only restyles and reorders: the selected route is thick, solid and on top.
  useEffect(() => {
    // Checkpoints shrink when zoomed out so they don't hide the lines.
    const size = Math.min(7, Math.max(1.5, (zoom - 4) * 1.3));
    [...drawn.current].sort((a, b) => (a.id === selected) - (b.id === selected)).forEach(({ id, color, line, dots }) => {
      const on = id === selected;
      line.setStyle({ color, weight: on ? 7 : 3.5, opacity: 1, dashArray: on ? null : "8 8" }).bringToFront();
      const style = on
        ? { radius: size, stroke: size >= 4, weight: 2, fillOpacity: 1 }
        : { radius: Math.max(1, size * 0.4), stroke: false, fillOpacity: 0.5 };
      dots.forEach((dot) => dot.setStyle(style).bringToFront());
    });

    // Move each label to a spot where its route is visibly separate and no other label is in the
    // way; hide it if there is none at this zoom. The selected route gets first choice.
    const m = map.current, placed = [];
    [...drawn.current].sort((a, b) => (b.id === selected) - (a.id === selected)).forEach(({ label, spots }) => {
      const spot = spots.find(({ at, gap }) => {
        const p = m.project(at, m.getZoom());
        return p.distanceTo(m.project([at[0] + gap, at[1]], m.getZoom())) >= 8 &&
          placed.every((q) => Math.abs(p.x - q.x) > 68 || Math.abs(p.y - q.y) > 26);
      });
      label.setOpacity(spot ? 1 : 0);
      if (spot) {
        label.setLatLng(spot.at);
        placed.push(m.project(spot.at, m.getZoom()));
      }
    });
  }, [plan, selected, zoom]);

  return <div ref={el} className="map" />;
}
