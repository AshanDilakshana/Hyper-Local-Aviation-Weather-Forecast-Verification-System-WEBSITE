export type Role = 'forecaster' | 'pilot' | 'admin';

export type AuthUser = {
  name: string;
  initials: string;
  role: Role;
  title: string;
  reference: string;
  email: string;
  phone: string;
  organisation: string;
  station: string;
};

export const roleMeta: Record<Role, { label: string; title: string; home: string; blurb: string }> = {
  forecaster: {
    label: 'Forecaster',
    title: 'Meteorological Officer',
    home: '/',
    blurb: 'Monitor live METAR feeds, verify meteorological data and publish aerodrome forecasts.'
  },
  pilot: {
    label: 'Pilot',
    title: 'Flight Crew',
    home: '/pilot',
    blurb: 'Review verified aerodrome conditions, request briefings and download aviation charts.'
  },
  admin: {
    label: 'Administrator',
    title: 'System Admin',
    home: '/admin',
    blurb: 'Manage users, flight schedules, route alternatives and monitor system logs.'
  }
};
