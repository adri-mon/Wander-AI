import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { Stop } from "../types/itinerary";

interface RouteMapProps {
  stops: Stop[];
  onSelectStop?: (stop: Stop) => void;
}

export function RouteMap({ stops, onSelectStop }: RouteMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerGroupRef = useRef<L.LayerGroup | null>(null);

  // Initialize map once
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      center: [22.5726, 88.3639],
      zoom: 12,
    });

    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 19,
    }).addTo(map);

    layerGroupRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;

    return () => {
      map.remove();
      mapRef.current = null;
      layerGroupRef.current = null;
    };
  }, []);

  // Re-render markers and route line when stops change
  useEffect(() => {
    const map = mapRef.current;
    const layer = layerGroupRef.current;
    if (!map || !layer) return;

    layer.clearLayers();

    const validStops = stops.filter(
      (s) => Number.isFinite(s.lat) && Number.isFinite(s.lng)
    );
    if (validStops.length === 0) return;

    const latLngs: L.LatLngExpression[] = validStops.map((s) => [s.lat, s.lng]);

    // Route polyline connecting stops in order
    if (latLngs.length > 1) {
      L.polyline(latLngs, {
        color: "#2563eb",
        weight: 4,
        opacity: 0.8,
        dashArray: "6 6",
      }).addTo(layer);
    }

    // Numbered markers
    validStops.forEach((stop, index) => {
      const markerIcon = L.divIcon({
        className: "custom-stop-marker",
        html: `<div style="
          width: 26px; height: 26px; border-radius: 50%;
          background: #1d4ed8; color: #fff; font-weight: 700;
          font-size: 12px; display: flex; align-items: center;
          justify-content: center; border: 2px solid #fff;
          box-shadow: 0 2px 6px rgba(0,0,0,0.3);
        ">${index + 1}</div>`,
        iconSize: [26, 26],
        iconAnchor: [13, 13],
      });

      const marker = L.marker([stop.lat, stop.lng], { icon: markerIcon }).addTo(
        layer
      );

      marker.bindPopup(
        `<strong>${index + 1}. ${stop.name}</strong><br/>
         <span style="text-transform:capitalize;">${stop.category}</span>
         ${stop.startTime ? ` • ${stop.startTime}` : ""}`
      );

      if (onSelectStop) {
        marker.on("click", () => onSelectStop(stop));
      }
    });

    const bounds = L.latLngBounds(latLngs);
    map.fitBounds(bounds, { padding: [40, 40], maxZoom: 15 });
  }, [stops, onSelectStop]);

  return (
    <div
      ref={containerRef}
      style={{
        width: "100%",
        height: "100%",
        minHeight: "360px",
        borderRadius: "12px",
        overflow: "hidden",
      }}
    />
  );
}
