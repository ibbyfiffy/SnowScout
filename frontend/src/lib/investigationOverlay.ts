import type { Feature, FeatureCollection, Point } from 'geojson'
import type { CircleLayerSpecification, GeoJSONSource, Map, SymbolLayerSpecification } from 'maplibre-gl'
import type { InvestigationLocation } from './investigation'

export const INVESTIGATION_SOURCE_ID = 'investigation-results-source'
export const INVESTIGATION_CIRCLE_LAYER_ID = 'investigation-results-circle-layer'
export const INVESTIGATION_LABEL_LAYER_ID = 'investigation-results-label-layer'

export type InvestigationPointProperties = {
  mountain_id: string
  name: string
  label: string
  selected: boolean
}

export type InvestigationPoint = Feature<Point, InvestigationPointProperties>
export type InvestigationCollection = FeatureCollection<Point, InvestigationPointProperties>

export function formatInvestigationMetric(location: InvestigationLocation): string {
  if (location.ranked_metric === null || location.ranked_value === null) return ''
  const value = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(location.ranked_value)
  switch (location.ranked_metric) {
    case 'snowfall': return `Snowfall ${value} in`
    case 'wind_speed': return `Peak wind ${value} mph`
    case 'wind_gust': return `Peak gust ${value} mph`
    case 'temperature_min': return `Minimum ${value} °F`
    case 'temperature_max': return `Maximum ${value} °F`
  }
}

export function buildInvestigationCollection(
  locations: InvestigationLocation[],
  selectedMountainId: string | null,
): InvestigationCollection {
  const features: InvestigationPoint[] = locations.map((location) => ({
    type: 'Feature',
    id: location.mountain_id,
    geometry: { type: 'Point', coordinates: [location.longitude, location.latitude] },
    properties: {
      mountain_id: location.mountain_id,
      name: location.name,
      label: formatInvestigationMetric(location),
      selected: location.mountain_id === selectedMountainId,
    },
  }))
  return { type: 'FeatureCollection', features }
}

export function syncInvestigationOverlay(
  map: Map,
  locations: InvestigationLocation[],
  selectedMountainId: string | null,
): void {
  if (!map.getSource(INVESTIGATION_SOURCE_ID)) {
    map.addSource(INVESTIGATION_SOURCE_ID, { type: 'geojson', data: buildInvestigationCollection([], null) })
  }
  if (!map.getLayer(INVESTIGATION_CIRCLE_LAYER_ID)) {
    map.addLayer({
      id: INVESTIGATION_CIRCLE_LAYER_ID,
      type: 'circle',
      source: INVESTIGATION_SOURCE_ID,
      paint: {
        'circle-radius': ['case', ['boolean', ['get', 'selected'], false], 10, 7],
        'circle-color': ['case', ['boolean', ['get', 'selected'], false], '#c47a25', '#36593f'],
        'circle-stroke-color': '#fffdf8',
        'circle-stroke-width': 2,
        'circle-opacity': 0.96,
      },
    } as CircleLayerSpecification)
  }
  if (!map.getLayer(INVESTIGATION_LABEL_LAYER_ID)) {
    map.addLayer({
      id: INVESTIGATION_LABEL_LAYER_ID,
      type: 'symbol',
      source: INVESTIGATION_SOURCE_ID,
      layout: {
        'text-field': ['case', ['==', ['get', 'label'], ''], ['get', 'name'], ['concat', ['get', 'name'], '\n', ['get', 'label']]],
        'text-font': ['Open Sans Regular'],
        'text-size': 11,
        'text-offset': [0, 1.4],
        'text-anchor': 'top',
        'text-allow-overlap': true,
        'text-ignore-placement': true,
      },
      paint: {
        'text-color': '#1e2a22',
        'text-halo-color': '#fffdf8',
        'text-halo-width': 1.5,
      },
    } as SymbolLayerSpecification)
  }
  const source = map.getSource(INVESTIGATION_SOURCE_ID) as GeoJSONSource
  source.setData(buildInvestigationCollection(locations, selectedMountainId))
}
