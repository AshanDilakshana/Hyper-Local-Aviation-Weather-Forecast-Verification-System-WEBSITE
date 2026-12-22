import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import { Loader2Icon, RefreshCwIcon } from 'lucide-react';
import axios from 'axios';
import { API_BASE } from '../config/api';
import { useAuth } from '../contexts/AuthContext';
import { ObservationTable } from '../components/ui/ObservationTable';
import { Panel } from '../components/ui/Panel';
import { SegmentedControl } from '../components/ui/SegmentedControl';
import { Sparkline } from '../components/ui/Sparkline';
import { ForecastMap } from '../components/dashboard/ForecastMap';
import { MetarCard } from '../components/dashboard/MetarCard';
import type { Observation, Series } from '../types/weather';

export function Dashboard() {
  const [range, setRange] = useState('06h - records');
  const { user } = useAuth();
  const navigate = useNavigate();

  const [recentObservations, setRecentObservations] = useState<Observation[]>([]);
  const [trendSeries, setTrendSeries] = useState<Series[]>([]);
  const [lastUpdated, setLastUpdated] = useState<string>('--');
  const [loading, setLoading] = useState<boolean>(true);
  const [syncing, setSyncing] = useState<boolean>(false);
  const [currentMetarData, setCurrentMetarData] = useState<any>(null);

  const fetchData = useCallback(async (selectedRange: string) => {
    setLoading(true);
    try {
      const limit = selectedRange.startsWith('12h') ? 24 : 12;
      const [currentRes, recentRes] = await Promise.all([
        axios.get(`${API_BASE}/live-metrology/current`),
        axios.get(`${API_BASE}/live-metrology/recent?limit=${limit}`)
      ]);

      const curr = currentRes.data;
      const recent = recentRes.data;

      setCurrentMetarData({ ...curr, recentClouds: recent[0]?.clouds });

      const formattedDate = new Date(curr.year, curr.month - 1, curr.date).toLocaleDateString('en-GB', {
        day: '2-digit',
        month: 'short',
        year: 'numeric'
      });
      const timeStr = String(curr.time_utc).padStart(4, '0');
      setLastUpdated(`${timeStr} UTC · ${formattedDate}`);

      const obs: Observation[] = recent.map((r: any) => {
        const time = String(r.time_utc).padStart(4, '0');
        return {
          time: `${time.slice(0, 2)}:${time.slice(2, 4)} UTC`,
          temperature: r.dry_temp_c != null ? `${r.dry_temp_c} °C` : '--',
          dewPoint: r.dew_point_c != null ? `${r.dew_point_c} °C` : '--',
          pressure: r.qnh_hpa != null ? `${r.qnh_hpa} hPa` : '--',
          humidity: r.rh_percent != null ? `${r.rh_percent}%` : '--',
          windSpeed: r.wind_speed_kts != null ? `${r.wind_speed_kts} kt` : '--',
          windDirection: r.wind_dir != null ? `${r.wind_dir}°` : '--',
          visibility: r.visibility != null ? (r.visibility >= 9999 ? '10+ km' : `${(r.visibility / 1000).toFixed(1)} km`) : '--',
          cloudCoverage: r.clouds || 'NSC',
          rainfall: r.weather || 'NIL'
        };
      });
      setRecentObservations(obs);

      const recentAsc = [...recent].reverse();
      const temps = recentAsc.map((r: any) => r.dry_temp_c).filter((v: any) => v != null);
      const pressures = recentAsc.map((r: any) => r.qnh_hpa).filter((v: any) => v != null);
      const humidities = recentAsc.map((r: any) => r.rh_percent).filter((v: any) => v != null);
      const winds = recentAsc.map((r: any) => r.wind_speed_kts).filter((v: any) => v != null);

      const times = recentAsc.map((r: any) => {
        const t = String(r.time_utc).padStart(4, '0');
        return `${t.slice(0, 2)}:${t.slice(2, 4)}`;
      });

      const trends: Series[] = [
        { label: 'Temperature', value: `${curr.dry_temp_c ?? '--'}°C`, color: '#FBBF24', points: temps, xLabels: times, unit: '°' },
        { label: 'Wind Speed', value: `${curr.wind_speed_kts ?? '--'} kt`, color: '#22D3EE', points: winds, xLabels: times, unit: 'kt' },
        { label: 'Pressure (QNH)', value: `${curr.qnh_hpa ?? '--'} hPa`, color: '#38BDF8', points: pressures, xLabels: times, unit: '' },
        { label: 'Humidity', value: `${curr.rh_percent ?? '--'}% RH`, color: '#10B981', points: humidities, xLabels: times, unit: '%' }
      ];
      setTrendSeries(trends);
    } catch (err) {
      console.error('Failed to load dashboard data', err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData(range);
  }, [range, fetchData]);

  const handleManualSync = async () => {
    setSyncing(true);
    try {
      await axios.post(`${API_BASE}/live-metrology/sync`);
      await fetchData(range);
    } catch (err) {
      console.error('Manual METAR sync failed:', err);
    } finally {
      setSyncing(false);
    }
  };

  return (
    <motion.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      transition={{ duration: 0.5 }}
      className="flex flex-col gap-8"
    >
      <header className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <div className="inline-flex items-center gap-2 rounded-full bg-accent/10 px-3.5 py-1 mb-3 border border-accent/20 backdrop-blur-sm">
            <span className="relative flex h-2 w-2">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-accent opacity-75"></span>
              <span className="relative inline-flex rounded-full h-2 w-2 bg-accent"></span>
            </span>
            <span className="text-[10px] font-bold uppercase tracking-[0.2em] text-accent">Department of Meteorology Operations</span>
          </div>
          <h1 className="text-3xl md:text-4xl font-black tracking-tight text-white">METAR Operations Dashboard</h1>
          <p className="mt-1 text-sm text-slate-400 font-medium">
            VCBI automated live station observations · <span className="text-slate-300 font-bold tabular-nums">{lastUpdated}</span>
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={handleManualSync}
            disabled={syncing}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-line-strong bg-panel px-4 py-3 text-xs font-bold text-slate-200 transition-colors hover:border-accent hover:text-white disabled:opacity-60"
          >
            <RefreshCwIcon className={`h-4 w-4 ${syncing ? 'animate-spin text-accent' : ''}`} />
            {syncing ? 'Syncing METAR...' : 'Sync Live METAR'}
          </button>
          {user?.role === 'forecaster' ? (
            <motion.button
              whileHover={{ scale: 1.03, boxShadow: '0 0 25px rgba(234,179,8,0.4)' }}
              whileTap={{ scale: 0.98 }}
              type="button"
              onClick={() => navigate('/forecasting')}
              className="inline-flex items-center justify-center gap-2.5 rounded-xl bg-gradient-to-r from-accent to-amber-500 px-6 py-3.5 text-xs font-extrabold text-slate-900 shadow-lg shadow-accent/20 transition-all focus:outline-none focus-visible:ring-2 focus-visible:ring-white"
            >
              Forecast Verification &amp; Publishing
            </motion.button>
          ) : null}
        </div>
      </header>

      {loading ? (
        <div className="flex h-64 items-center justify-center rounded-xl border border-line bg-panel">
          <Loader2Icon className="h-8 w-8 animate-spin text-accent-soft" />
        </div>
      ) : (
        <>
          <p className="text-sm text-slate-400">Last updated: {lastUpdated}</p>

          {currentMetarData && (
            <MetarCard
              timeUtc={currentMetarData.time_utc}
              date={new Date(currentMetarData.year, currentMetarData.month - 1, currentMetarData.date)}
              windDir={currentMetarData.wind_dir}
              windSpeed={currentMetarData.wind_speed_kts}
              visibility={currentMetarData.visibility}
              qnh={currentMetarData.qnh_hpa}
              temp={currentMetarData.dry_temp_c}
              dew={currentMetarData.dew_point_c}
              clouds={currentMetarData.clouds || currentMetarData.recentClouds || 'NSC'}
              lastUpdatedText={lastUpdated.split('·')[0]}
            />
          )}

          <Panel
            title="Recent METAR weather observations"
            subtitle={`Last refreshed ${lastUpdated}`}
            action={
              <SegmentedControl
                label="Observation window"
                options={['06h - records', '12h - records']}
                value={range}
                onChange={setRange}
              />
            }
          >
            <div className="max-h-[400px] overflow-y-auto">
              <ObservationTable
                rows={recentObservations}
                timeLabel="Timestamp (UTC)"
                caption={`Recent METAR observations, ${range}`}
              />
            </div>
          </Panel>

          <div className="grid gap-6 xl:grid-cols-3">
            <div className="xl:col-span-2">
              <ForecastMap
                temp={currentMetarData?.dry_temp_c}
                windSpeed={currentMetarData?.wind_speed_kts}
                windDir={currentMetarData?.wind_dir}
              />
            </div>
            <div className="xl:col-span-1 flex flex-col">
              <Panel title="Historical METAR observation trends" subtitle="Recent History · Automatic station VCBI" className="h-full flex flex-col">
                <div className="flex-1 flex flex-col gap-8 overflow-y-auto pr-2 pt-2 pb-4">
                  {trendSeries.map((series, index) => (
                    <div key={series.label} className={index !== trendSeries.length - 1 ? 'border-b border-line pb-6' : ''}>
                      <div className="flex items-center justify-between">
                        <span className="text-xs text-slate-400">{series.label}</span>
                        <span className="text-xs font-semibold text-slate-100">{series.value}</span>
                      </div>
                      <div className="mt-4">
                        <Sparkline
                          points={series.points}
                          color={series.color}
                          showAxes={true}
                          xLabels={series.xLabels}
                          yFormatter={(v) => `${v}${series.unit}`}
                          ariaLabel={`${series.label} trend, currently ${series.value}`}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              </Panel>
            </div>
          </div>
        </>
      )}
    </motion.div>
  );
}
