import React, { useState, useEffect, useCallback } from 'react';
import axios from 'axios';
import { motion } from 'framer-motion';
import {
  ArrowDownIcon,
  ArrowRightIcon,
  RefreshCwIcon,
  CompassIcon,
  GaugeIcon,
  ThermometerIcon,
  CopyCheckIcon
} from 'lucide-react';
import { API_BASE } from '../config/api';
import { MetricCard } from '../components/ui/MetricCard';
import { ObservationTable } from '../components/ui/ObservationTable';
import { Panel } from '../components/ui/Panel';
import { VerificationForm } from '../components/forecast/VerificationForm';
import { Modal } from '../components/ui/Modal';
import { useTheme } from '../contexts/ThemeContext';

const formatAviationTime = (dateNum: number, timeStr: string) => {
  if (!dateNum || !timeStr) return '--';
  const dd = dateNum.toString().padStart(2, '0');
  const hhmm = String(timeStr).padStart(4, '0').split(':').slice(0, 2).join('');
  return `${dd}${hhmm}Z`;
};

const formatIsoToAviationTime = (isoString: string) => {
  if (!isoString) return '--';
  const d = new Date(isoString);
  const dd = d.getUTCDate().toString().padStart(2, '0');
  const hh = d.getUTCHours().toString().padStart(2, '0');
  const mm = d.getUTCMinutes().toString().padStart(2, '0');
  return `${dd}${hh}${mm}Z`;
};

export function WeatherForecasting() {
  const [liveData, setLiveData] = useState<any>(null);
  const [physicsData, setPhysicsData] = useState<any>(null);
  const [runwayHeading, setRunwayHeading] = useState<40 | 220>(40);
  const [recentData, setRecentData] = useState<any[]>([]);
  const [recentVerified, setRecentVerified] = useState<any[]>([]);
  const [lastVerified, setLastVerified] = useState<any>(null);

  const [refreshing, setRefreshing] = useState(false);
  const [lastUpdated, setLastUpdated] = useState<string>('--');

  const [obsDuration, setObsDuration] = useState<6 | 12>(6);
  const [editData, setEditData] = useState<any>(null);
  const [prefillMetar, setPrefillMetar] = useState<any>(null);
  const [isDensityModalOpen, setIsDensityModalOpen] = useState(false);

  const { theme } = useTheme();
  const isDark = theme === 'dark';
  const bgImage = isDark ? '/aviation_runway_clouds.jpg' : '/aviation_runway_daylight.jpg';

  const fetchLiveData = useCallback(async () => {
    try {
      const res = await axios.get(`${API_BASE}/live-metrology/current`);
      setLiveData(res.data);
      const timeStr = formatAviationTime(res.data.date, res.data.time_utc);
      setLastUpdated(timeStr);
    } catch (err) {
      console.error('Error fetching live data:', err);
    }
  }, []);

  const fetchAviationPhysics = useCallback(async (heading: number) => {
    try {
      const res = await axios.get(
        `${API_BASE}/live-metrology/aviation-metrics?runway_heading=${heading}`
      );
      setPhysicsData(res.data);
    } catch (err) {
      console.error('Error fetching aviation physics:', err);
    }
  }, []);

  const fetchRecentData = useCallback(async (duration: 6 | 12) => {
    try {
      const limit = duration === 6 ? 12 : 24;
      const res = await axios.get(`${API_BASE}/live-metrology/recent?limit=${limit}`);
      setRecentData(res.data);
    } catch (err) {
      console.error('Error fetching recent data:', err);
    }
  }, []);

  const fetchLastVerified = useCallback(async () => {
    try {
      const res = await axios.get(`${API_BASE}/forecasts/verified/latest`);
      setLastVerified(res.data);
    } catch {
      setLastVerified(null);
    }
  }, []);

  const fetchRecentVerified = useCallback(async (duration: 6 | 12) => {
    try {
      const limit = duration === 6 ? 6 : 12;
      const res = await axios.get(`${API_BASE}/forecasts/recent-verified?limit=${limit}`);
      setRecentVerified(res.data);
    } catch (err) {
      console.error('Error fetching recent verified forecasts:', err);
    }
  }, []);

  useEffect(() => {
    fetchLiveData();
    fetchLastVerified();
  }, [fetchLiveData, fetchLastVerified]);

  useEffect(() => {
    fetchAviationPhysics(runwayHeading);
  }, [runwayHeading, fetchAviationPhysics]);

  useEffect(() => {
    fetchRecentData(obsDuration);
    fetchRecentVerified(obsDuration);
  }, [obsDuration, fetchRecentData, fetchRecentVerified]);

  const runRefresh = async () => {
    setRefreshing(true);
    try {
      await axios.post(`${API_BASE}/live-metrology/sync`);
    } catch {
      // Proceed to reload DB data even if live sync times out
    }
    await Promise.all([
      fetchLiveData(),
      fetchAviationPhysics(runwayHeading),
      fetchRecentData(obsDuration),
      fetchLastVerified(),
      fetchRecentVerified(obsDuration)
    ]);
    setRefreshing(false);
  };

  const mappedCurrentMetrics = [
    { label: 'Temperature', value: liveData?.dry_temp_c != null ? `${liveData.dry_temp_c}` : '--', unit: '°C', tone: 'amber' as const },
    { label: 'Pressure (QNH)', value: liveData?.qnh_hpa != null ? `${liveData.qnh_hpa}` : '--', unit: 'hPa', tone: 'sky' as const },
    { label: 'Visibility', value: liveData?.visibility != null ? `${liveData.visibility}` : '--', unit: 'm', tone: 'green' as const },
    { label: 'Humidity', value: liveData?.rh_percent != null ? `${liveData.rh_percent}` : '--', unit: '% RH', tone: 'cyan' as const },
    { label: 'Wind speed', value: liveData?.wind_speed_kts != null ? `${liveData.wind_speed_kts}` : '--', unit: 'kt', tone: 'emerald' as const },
    { label: 'Wind direction', value: liveData?.wind_dir != null ? `${liveData.wind_dir}` : '--', unit: '°', tone: 'emerald' as const },
    { label: 'Cloud base', value: liveData?.clouds ? liveData.clouds.split(' ')[0] : '--', unit: '', tone: 'slate' as const },
    { label: 'Dew Point', value: liveData?.dew_point_c != null ? `${liveData.dew_point_c}` : '--', unit: '°C', tone: 'emerald' as const }
  ];

  const verifiedMetrics = [
    { label: 'Temperature', value: lastVerified?.dry_temp_c != null ? `${Number(lastVerified.dry_temp_c).toFixed(1)}` : '--', unit: '°C' },
    { label: 'Dew Point', value: lastVerified?.dew_point_c != null ? `${Number(lastVerified.dew_point_c).toFixed(1)}` : '--', unit: '°C' },
    { label: 'Pressure', value: lastVerified?.qnh_hpa != null ? `${lastVerified.qnh_hpa}` : '--', unit: 'hPa' },
    { label: 'Wind speed', value: lastVerified?.wind_speed_kts != null ? `${lastVerified.wind_speed_kts}` : '--', unit: 'kt' },
    { label: 'Wind direction', value: lastVerified?.wind_dir != null ? `${lastVerified.wind_dir}` : '--', unit: '°' },
    { label: 'Humidity', value: lastVerified?.rh_percent != null ? `${lastVerified.rh_percent}` : '--', unit: '% RH' },
    { label: 'Cloud base', value: lastVerified?.clouds ? lastVerified.clouds : '--', unit: '' },
    { label: 'Visibility', value: lastVerified?.visibility != null ? `${(Number(lastVerified.visibility) / 1000).toFixed(1)}` : '--', unit: 'km' }
  ];

  const mappedVerifiedDetails = [
    { label: 'Forecast ID', value: lastVerified ? `VF-${lastVerified.id}` : '--' },
    { label: 'Target Valid Time', value: lastVerified ? formatIsoToAviationTime(lastVerified.target_time) : '--' },
    { label: 'Verified At', value: lastVerified ? formatIsoToAviationTime(lastVerified.created_at) : '--' },
    { label: 'Remarks', value: lastVerified?.remarks || 'None' },
    { label: 'Status', value: lastVerified ? 'Verified & Active for Pilots' : 'No Active Forecast' }
  ];

  const mappedRecentObservations = recentData.map((obs) => ({
    time: formatAviationTime(obs.date, obs.time_utc),
    temperature: obs.dry_temp_c != null ? `${Number(obs.dry_temp_c).toFixed(1)} °C` : '--',
    dewPoint: obs.dew_point_c != null ? `${Number(obs.dew_point_c).toFixed(1)} °C` : '--',
    pressure: obs.qnh_hpa != null ? `${obs.qnh_hpa} hPa` : '--',
    humidity: obs.rh_percent != null ? `${obs.rh_percent}%` : '--',
    windSpeed: obs.wind_speed_kts != null ? `${obs.wind_speed_kts} kt` : '--',
    windDirection: obs.wind_dir != null ? `${obs.wind_dir}°` : '--',
    visibility: obs.visibility != null ? `${obs.visibility} m` : '--',
    cloudCoverage: `${obs.clouds || 'NSC'}`,
    rainfall: obs.weather || 'NIL'
  }));

  const mappedRecentVerified = recentVerified.map((item) => ({
    time: formatIsoToAviationTime(item.target_time),
    temperature: item.dry_temp_c != null ? `${Number(item.dry_temp_c).toFixed(1)} °C` : '--',
    dewPoint: item.dew_point_c != null ? `${Number(item.dew_point_c).toFixed(1)} °C` : '--',
    pressure: item.qnh_hpa != null ? `${item.qnh_hpa} hPa` : '--',
    humidity: item.rh_percent != null ? `${item.rh_percent}%` : '--',
    windSpeed: item.wind_speed_kts != null ? `${item.wind_speed_kts} kt` : '--',
    windDirection: item.wind_dir != null ? `${item.wind_dir}°` : '--',
    visibility: item.visibility != null ? `${item.visibility} m` : '--',
    cloudCoverage: item.clouds || '--',
    rainfall: item.remarks || '--'
  }));

  const daClassColor =
    physicsData?.density_altitude?.classification === 'HIGH'
      ? 'text-rose-400'
      : physicsData?.density_altitude?.classification === 'ELEVATED'
        ? 'text-amber-400'
        : 'text-emerald-400';

  return (
    <motion.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      transition={{ duration: 0.5 }}
      className="flex flex-col gap-8"
    >
      {/* Hero / Live METAR Section */}
      <motion.section
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.6, ease: 'easeOut' }}
        className="relative overflow-hidden rounded-3xl border border-line/60 bg-panel/85 backdrop-blur-xl p-6 sm:p-8 transition-all"
      >
        <div className="absolute inset-0 z-0 overflow-hidden pointer-events-none">
          <img
            src={bgImage}
            alt="Aviation runway background"
            className="h-full w-full object-cover object-center transition-all duration-500"
          />
          <div className={`absolute inset-0 transition-colors duration-500 ${isDark ? 'bg-black/80' : 'bg-white/70 backdrop-blur-[0.5px]'}`} />
        </div>

        <div className="relative z-10 flex flex-col md:flex-row md:items-start justify-between gap-6 mb-10">
          <div className="flex flex-col items-start max-w-2xl">
            <div className="inline-flex items-center gap-2.5 rounded-full bg-accent/10 px-4 py-1.5 mb-5 border border-accent/25 backdrop-blur-md shadow-sm">
              <span className="relative flex h-2 w-2">
                <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-accent opacity-75"></span>
                <span className="relative inline-flex rounded-full h-2 w-2 bg-accent"></span>
              </span>
              <span className="text-[10px] font-bold uppercase tracking-[0.2em] text-accent">
                VCBI Meteorological Desk
              </span>
            </div>

            <h1 className="text-3xl md:text-5xl font-black text-transparent bg-clip-text bg-gradient-to-r from-accent via-amber-300 to-amber-500 mb-3 tracking-tight">
              Forecast Verification &amp; Publishing
            </h1>
            <p
              style={{ color: '#ffffff' }}
              className="text-white font-semibold text-sm md:text-base leading-relaxed drop-shadow-[0_2px_4px_rgba(0,0,0,0.9)]"
            >
              Live VCBI station observations, automated runway physics calculations, and official take-off forecast publishing for flight briefings.
            </p>
          </div>

          <motion.button
            whileHover={{ scale: 1.02 }}
            whileTap={{ scale: 0.98 }}
            type="button"
            onClick={runRefresh}
            disabled={refreshing}
            className="group shrink-0 inline-flex items-center gap-3 rounded-2xl bg-panelDeep/90 backdrop-blur-md border border-line/80 px-6 py-3.5 text-sm font-semibold text-slate-200 shadow-lg transition-all hover:border-accent hover:shadow-accent/10 disabled:opacity-60"
          >
            <RefreshCwIcon className={`h-5 w-5 ${refreshing ? 'animate-spin text-accent' : 'text-slate-400 group-hover:text-accent transition-colors'}`} />
            <span className="flex flex-col items-start">
              <span className="text-[10px] uppercase tracking-wider text-slate-400 leading-none mb-1">
                {refreshing ? 'Syncing METAR...' : 'Last METAR Sync'}
              </span>
              <span className="leading-none text-white font-bold tabular-nums">{lastUpdated}</span>
            </span>
          </motion.button>
        </div>

        <div className="relative z-10 grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4 sm:gap-5">
          {mappedCurrentMetrics.map((metric) => (
            <MetricCard key={metric.label} {...metric} />
          ))}
        </div>
      </motion.section>

      {/* Deterministic Aviation Physics & Runway Analysis (Non-AI) */}
      <motion.section
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.6, delay: 0.1 }}
        className="rounded-3xl border border-line/70 bg-panel/85 backdrop-blur-xl p-6 sm:p-7"
      >
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between border-b border-line/50 pb-5 mb-6">
          <div>
            <h2 className="text-xl font-bold text-white">Live Aviation Physics &amp; Runway Analysis</h2>
            <p className="text-xs text-slate-400 mt-1">
              Deterministic ICAO standard atmosphere &amp; runway trigonometry computed directly from live VCBI METAR observations.
            </p>
          </div>
          <div className="flex items-center gap-2 bg-ink rounded-lg p-1 border border-line self-start">
            <button
              type="button"
              onClick={() => setRunwayHeading(40)}
              className={`px-3 py-1.5 text-xs font-bold rounded-md transition-colors ${runwayHeading === 40 ? 'bg-accent text-slate-900' : 'text-slate-400 hover:text-white'}`}
            >
              RWY 04 (040°)
            </button>
            <button
              type="button"
              onClick={() => setRunwayHeading(220)}
              className={`px-3 py-1.5 text-xs font-bold rounded-md transition-colors ${runwayHeading === 220 ? 'bg-accent text-slate-900' : 'text-slate-400 hover:text-white'}`}
            >
              RWY 22 (220°)
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
          {/* Runway Headwind / Crosswind Card */}
          <article className="flex flex-col justify-between rounded-2xl border border-line/60 bg-panelDeep/80 p-5 shadow-sm">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <CompassIcon className="h-4 w-4 text-sky-400" />
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">Runway Wind Vector (HW / CW)</h3>
              </div>
              <span className="text-xs font-semibold text-accent-pale bg-accent/10 px-2.5 py-0.5 rounded-full border border-accent/20">
                {physicsData?.runway_wind?.runway ?? (runwayHeading === 40 ? 'RWY 04' : 'RWY 22')}
              </span>
            </div>

            <div className="mt-4 grid grid-cols-2 gap-4">
              <div className="flex flex-col">
                <span className="flex items-center gap-1.5 text-xs font-medium text-slate-400 mb-1">
                  <ArrowDownIcon className="h-3.5 w-3.5 shrink-0 text-emerald-400" aria-hidden="true" />
                  Headwind:
                </span>
                <span className="text-2xl font-black text-white tabular-nums">
                  {physicsData?.runway_wind?.headwind_kts !== undefined
                    ? Number(physicsData.runway_wind.headwind_kts).toFixed(1)
                    : '--'}{' '}
                  <span className="text-xs font-semibold text-slate-400">kt</span>
                </span>
              </div>
              <div className="flex flex-col">
                <span className="flex items-center gap-1.5 text-xs font-medium text-slate-400 mb-1">
                  <ArrowRightIcon className="h-3.5 w-3.5 shrink-0 text-sky-400" aria-hidden="true" />
                  Crosswind:
                </span>
                <span className="text-2xl font-black text-white tabular-nums">
                  {physicsData?.runway_wind?.crosswind_kts !== undefined
                    ? Number(physicsData.runway_wind.crosswind_kts).toFixed(1)
                    : '--'}{' '}
                  <span className="text-xs font-semibold text-slate-400">kt</span>
                </span>
              </div>
            </div>

            <div className="mt-4 pt-2.5 border-t border-line/40 flex items-center justify-between text-[11px] text-slate-400">
              <span>{physicsData?.runway_wind?.message ?? 'Calculated from live METAR wind'}</span>
              <span className="text-emerald-400 font-semibold shrink-0 ml-2">
                {physicsData?.runway_wind?.status ?? 'ICAO'}
              </span>
            </div>
          </article>

          {/* Density Altitude & VCBI Classification Card */}
          <button
            type="button"
            onClick={() => setIsDensityModalOpen(true)}
            className="rounded-2xl border border-accent/40 bg-gradient-to-r from-panel/90 via-panelDeep/95 to-panel/90 p-5 text-left transition-all hover:border-accent group flex flex-col justify-between gap-3 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent shadow-lg"
          >
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <div className="h-7 w-7 rounded-xl bg-accent/15 border border-accent/30 flex items-center justify-center shrink-0">
                  <GaugeIcon className="h-4 w-4 text-accent" />
                </div>
                <h3 className="text-xs font-bold text-white group-hover:text-accent-pale transition-colors uppercase tracking-wider">
                  Density Altitude &amp; Classification
                </h3>
              </div>
              <ArrowRightIcon className="h-4 w-4 text-slate-500 group-hover:text-accent group-hover:translate-x-0.5 transition-all" />
            </div>

            <div className="mt-2 grid grid-cols-2 gap-4">
              <div className="flex flex-col">
                <p className="flex items-baseline gap-1.5">
                  <span className="text-2xl font-black tracking-tight text-white tabular-nums">
                    {physicsData?.density_altitude?.density_altitude_ft !== undefined
                      ? Number(physicsData.density_altitude.density_altitude_ft).toFixed(0)
                      : '--'}
                  </span>
                  <span className="text-xs font-semibold text-slate-400">ft</span>
                </p>
                <p className="text-[11px] text-slate-400 uppercase tracking-wider font-semibold">Density Altitude</p>
              </div>
              <div className="flex flex-col">
                <p className={`text-xl font-black tracking-wide uppercase truncate ${daClassColor}`}>
                  {physicsData?.density_altitude?.classification ?? '--'}
                </p>
                <p className="text-[11px] text-slate-400 uppercase tracking-wider font-semibold">VCBI Status</p>
              </div>
            </div>

            <div className="mt-3 pt-2.5 border-t border-line/40 flex items-center justify-between text-[11px] text-slate-400">
              <span>Click for ISA deviation &amp; performance</span>
              <span className="text-accent font-semibold">Details &rarr;</span>
            </div>
          </button>

          {/* Thermodynamics & Dewpoint Spread Card */}
          <article className="flex flex-col justify-between rounded-2xl border border-line/60 bg-panelDeep/80 p-5 shadow-sm">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <ThermometerIcon className="h-4 w-4 text-amber-400" />
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">Thermodynamic Spread</h3>
              </div>
              <span className="text-xs font-semibold text-emerald-400 bg-emerald-500/10 px-2.5 py-0.5 rounded-full border border-emerald-500/20">
                {physicsData?.flight_category ?? 'VFR'}
              </span>
            </div>

            <div className="mt-4 grid grid-cols-2 gap-4">
              <div className="flex flex-col">
                <span className="text-xs font-medium text-slate-400 mb-1">Dewpoint Spread</span>
                <span className="text-2xl font-black text-white tabular-nums">
                  {physicsData?.thermodynamics?.dewpoint_spread_c != null
                    ? `${physicsData.thermodynamics.dewpoint_spread_c}`
                    : '--'}{' '}
                  <span className="text-xs font-semibold text-slate-400">°C</span>
                </span>
              </div>
              <div className="flex flex-col">
                <span className="text-xs font-medium text-slate-400 mb-1">Fog / Mist Risk</span>
                <span
                  className={`text-xl font-black uppercase ${
                    physicsData?.thermodynamics?.fog_risk === 'ELEVATED' ? 'text-amber-400' : 'text-emerald-400'
                  }`}
                >
                  {physicsData?.thermodynamics?.fog_risk ?? '--'}
                </span>
              </div>
            </div>

            <div className="mt-4 pt-2.5 border-t border-line/40 flex items-center justify-between text-[11px] text-slate-400">
              <span>Magnus-Tetens RH: {physicsData?.thermodynamics?.rh_percent ?? '--'}%</span>
              <span>PA: {physicsData?.density_altitude?.pressure_altitude_ft != null ? `${Math.round(physicsData.density_altitude.pressure_altitude_ft)} ft` : '--'}</span>
            </div>
          </article>
        </div>
      </motion.section>

      {/* Duty Meteorologist Forecast Entry & Verification */}
      <section className="flex flex-col gap-4">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div>
            <h2 className="text-xl font-bold tracking-tight text-white" id="forecaster-verification-section">
              Duty Meteorologist Forecast Verification &amp; Publishing
            </h2>
            <p className="text-xs text-slate-400 mt-1">
              Enter take-off forecast parameters manually or bulk upload a CSV/Excel forecast sheet to publish for flight briefings.
            </p>
          </div>
          {liveData && (
            <button
              type="button"
              onClick={() => {
                setEditData(null);
                setPrefillMetar({ ...liveData, _ts: Date.now() });
              }}
              className="inline-flex items-center gap-2 self-start rounded-lg border border-accent/40 bg-accent/10 px-4 py-2 text-xs font-bold text-accent-pale transition-colors hover:bg-accent/20"
            >
              <CopyCheckIcon className="h-4 w-4" />
              Prefill Form with Current METAR
            </button>
          )}
        </div>
        <div className="rounded-xl border border-line bg-panel p-5 sm:p-6">
          <VerificationForm
            onSaveSuccess={() => {
              fetchLastVerified();
              fetchRecentVerified(obsDuration);
              setEditData(null);
            }}
            editData={editData}
            prefillMetar={prefillMetar}
          />
        </div>
      </section>

      <Panel
        title="Last Verified Forecast Details"
        subtitle={
          lastVerified
            ? 'Verified forecast data currently active for Pilot Briefing & Official PDF generation'
            : 'No verified forecasts published yet'
        }
        action={
          lastVerified ? (
            <button
              onClick={() => {
                setEditData(lastVerified);
                document.getElementById('forecaster-verification-section')?.scrollIntoView({ behavior: 'smooth' });
              }}
              className="text-xs font-semibold text-slate-400 hover:text-white px-3 py-1.5 rounded bg-ink border border-line transition-colors"
            >
              Edit Forecast
            </button>
          ) : undefined
        }
      >
        <div className="grid gap-8 lg:grid-cols-2">
          <dl className="flex flex-col gap-5">
            {mappedVerifiedDetails.map((detail) => (
              <div key={detail.label}>
                <dt className="text-[11px] tracking-wide text-slate-500">{detail.label}</dt>
                <dd className="mt-1 text-sm font-medium text-slate-200">{detail.value}</dd>
              </div>
            ))}
          </dl>
          <div className="grid grid-cols-2 gap-x-6 gap-y-6 sm:grid-cols-3">
            {verifiedMetrics.map((metric) => (
              <div key={metric.label}>
                <p className="text-[13px] text-slate-300">{metric.label}</p>
                <p className="mt-1 flex items-baseline gap-1.5">
                  <span className="text-2xl font-bold leading-8 text-white">{metric.value}</span>
                  {metric.unit ? <span className="text-xs text-slate-500">{metric.unit}</span> : null}
                </p>
              </div>
            ))}
          </div>
        </div>
      </Panel>

      <Panel
        title="Recent Verified Forecasts"
        subtitle="Historical take-off forecasts verified and published by Duty Meteorologists"
      >
        <div className="max-h-[400px] overflow-y-auto">
          <ObservationTable
            rows={mappedRecentVerified}
            timeLabel="Target Valid Time"
            caption="Recent verified forecasts"
          />
        </div>
      </Panel>

      <Panel
        title="Recent Weather Observations (METAR)"
        subtitle={`Live observation feed for verification · last updated ${lastUpdated}`}
        action={
          <div className="flex bg-ink rounded-lg p-1 border border-line">
            <button
              onClick={() => setObsDuration(6)}
              className={`px-3 py-1 text-xs font-semibold rounded-md transition-colors ${obsDuration === 6 ? 'bg-accent text-white' : 'text-slate-400 hover:text-white'}`}
            >
              6H
            </button>
            <button
              onClick={() => setObsDuration(12)}
              className={`px-3 py-1 text-xs font-semibold rounded-md transition-colors ${obsDuration === 12 ? 'bg-accent text-white' : 'text-slate-400 hover:text-white'}`}
            >
              12H
            </button>
          </div>
        }
      >
        <div className="max-h-[400px] overflow-y-auto">
          <ObservationTable
            rows={mappedRecentObservations}
            timeLabel="Observation Time"
            caption="Recent METAR observations"
          />
        </div>
      </Panel>

      <Modal
        isOpen={isDensityModalOpen}
        onClose={() => setIsDensityModalOpen(false)}
        title="VCBI Density Altitude & Performance Analysis"
      >
        <div className="flex flex-col gap-4">
          <div className="grid grid-cols-2 gap-4">
            <div className="rounded-lg bg-ink border border-line p-3">
              <p className="text-xs text-slate-400 mb-1">Density Altitude</p>
              <p className="text-lg font-bold text-white">
                {physicsData?.density_altitude?.density_altitude_ft !== undefined
                  ? `${Number(physicsData.density_altitude.density_altitude_ft).toFixed(0)} ft`
                  : '--'}
              </p>
            </div>
            <div className="rounded-lg bg-ink border border-line p-3">
              <p className="text-xs text-slate-400 mb-1">VCBI Classification</p>
              <p className={`text-lg font-bold uppercase ${daClassColor}`}>
                {physicsData?.density_altitude?.classification ?? '--'}
              </p>
            </div>
            <div className="rounded-lg bg-ink border border-line p-3">
              <p className="text-xs text-slate-400 mb-1">Pressure Altitude</p>
              <p className="text-lg font-bold text-white">
                {physicsData?.density_altitude?.pressure_altitude_ft !== undefined
                  ? `${Number(physicsData.density_altitude.pressure_altitude_ft).toFixed(0)} ft`
                  : '--'}
              </p>
            </div>
            <div className="rounded-lg bg-ink border border-line p-3">
              <p className="text-xs text-slate-400 mb-1">ISA Temperature</p>
              <p className="text-lg font-bold text-white">
                {physicsData?.density_altitude?.isa_temperature_c !== undefined
                  ? `${Number(physicsData.density_altitude.isa_temperature_c).toFixed(1)} °C`
                  : '--'}
              </p>
            </div>
            <div className="rounded-lg bg-ink border border-line p-3">
              <p className="text-xs text-slate-400 mb-1">Observed Temp / ISA Dev</p>
              <p className="text-lg font-bold text-white">
                {physicsData?.density_altitude?.temperature_c != null
                  ? `${physicsData.density_altitude.temperature_c}°C (ISA+${physicsData.density_altitude.isa_deviation_c}°C)`
                  : '--'}
              </p>
            </div>
            <div className="rounded-lg bg-ink border border-line p-3">
              <p className="text-xs text-slate-400 mb-1">Observed QNH</p>
              <p className="text-lg font-bold text-white">
                {physicsData?.density_altitude?.qnh_hpa != null
                  ? `${physicsData.density_altitude.qnh_hpa} hPa`
                  : '--'}
              </p>
            </div>
          </div>
          {physicsData?.density_altitude?.performance_impact && (
            <div className="rounded-lg bg-ink/50 border border-line p-3 mt-2">
              <p className="text-xs text-slate-400 mb-1">Aviation Performance Impact</p>
              <p className="text-sm text-slate-300">
                {physicsData.density_altitude.performance_impact}
              </p>
            </div>
          )}
        </div>
      </Modal>
    </motion.div>
  );
}
