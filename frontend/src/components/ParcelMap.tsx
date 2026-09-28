import { useEffect, useRef } from "react";
import maplibregl from "maplibre-gl";
import type { Feature, MultiPolygon, Polygon } from "geojson";
import type { ParcelEvidence } from "../api";
import "maplibre-gl/dist/maplibre-gl.css";

type Position = [number, number];

function positionsFor(parcel: ParcelEvidence): Position[] {
  const positions: Position[] = [];
  function visit(value: unknown) {
    if (Array.isArray(value) && typeof value[0] === "number" && typeof value[1] === "number") {
      positions.push([value[0], value[1]]);
    } else if (Array.isArray(value)) {
      value.forEach(visit);
    }
  }
  visit(parcel.geometry.coordinates);
  return positions;
}

export function ParcelMap({ parcel }: { parcel: ParcelEvidence }) {
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!containerRef.current) return;
    const feature: Feature<Polygon | MultiPolygon> = { type: "Feature", properties: {}, geometry: parcel.geometry };
    const map = new maplibregl.Map({ container: containerRef.current, style: "https://tiles.openfreemap.org/styles/liberty", center: [0, 0], zoom: 2 });
    map.addControl(new maplibregl.NavigationControl(), "top-right");
    map.on("load", () => {
      map.addSource("parcel", { type: "geojson", data: feature });
      map.addLayer({ id: "parcel-fill", type: "fill", source: "parcel", paint: { "fill-color": "#d86b54", "fill-opacity": 0.28 } });
      map.addLayer({ id: "parcel-outline", type: "line", source: "parcel", paint: { "line-color": "#9c3825", "line-width": 3 } });
      const bounds = new maplibregl.LngLatBounds();
      positionsFor(parcel).forEach(([longitude, latitude]) => bounds.extend([longitude, latitude]));
      if (!bounds.isEmpty()) map.fitBounds(bounds, { padding: 48, maxZoom: 16 });
    });
    return () => map.remove();
  }, [parcel]);

  return <div ref={containerRef} className="h-[28rem] w-full" data-testid="parcel-map" aria-label="Parcel map" />;
}
