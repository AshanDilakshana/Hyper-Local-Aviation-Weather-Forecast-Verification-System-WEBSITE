import type { BriefingRow, FlightStat } from '../types/aviation';

export const forecastStats: FlightStat[] = [
  { label: 'Route', value: 'VCBI → WSSS', icon: 'route' },
  { label: 'Flight duration', value: '3h 55m', icon: 'duration' },
  { label: 'Great-circle distance', value: '1,706 nm', icon: 'distance' },
  { label: 'Departure terminal', value: 'Terminal 1', icon: 'terminal' }
];

export const flightLevels: string[] = [
  'FL630',
  'FL450',
  'FL390',
  'FL340',
  'FL300',
  'FL240',
  'FL180',
  'FL100',
  'FL050'
];

export const requestMaps: string[] = ['WIND/TEMPERATURES', 'ICAO AREA D SIGWX'];

export const requestPreview: BriefingRow[] = [
  { label: 'Route', value: 'VCBI → WSSS' },
  { label: 'Forecast scope', value: 'Departure, en-route, destination' },
  { label: 'Approval routing', value: 'VCBI Met Forecast Desk' }
];

export const routeMapImage = '/ee0d623a-21d2-486d-bada-bc88b8876581.jpg';
