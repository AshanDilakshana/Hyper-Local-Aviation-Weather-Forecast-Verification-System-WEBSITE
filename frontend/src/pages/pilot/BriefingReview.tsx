import React, { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import axios from 'axios';
import { API_BASE } from '../../config/api';
import { useAuth } from '../../contexts/AuthContext';
import { LiveFeedBadge, PageHeading } from '../../components/pilot/PageHeading';
import { StatCard } from '../../components/pilot/StatCard';
import { RouteDiagram } from '../../components/pilot/RouteDiagram';
import { MetricTile } from '../../components/pilot/MetricTile';
import { StatusPill } from '../../components/pilot/StatusPill';
import { DocumentsTable } from '../../components/pilot/DocumentsTable';
import { forecastStats } from '../../data/flight';
import type { BriefingDocument, BriefingRow, WeatherMetric } from '../../types/aviation';

export function BriefingReview() {
  const { user } = useAuth();
  const [metrics, setMetrics] = useState<WeatherMetric[]>([]);
  const [briefing, setBriefing] = useState<BriefingRow[]>([]);
  const [recentDocs, setRecentDocs] = useState<BriefingDocument[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const fetchVerifiedData = async () => {
      try {
        const [fcRes, docsRes] = await Promise.allSettled([
          axios.get(`${API_BASE}/forecasts/verified/latest`),
          user?.reference
            ? axios.get(`${API_BASE}/pilot/my-documents?pilot_reference=${encodeURIComponent(user.reference)}`)
            : Promise.resolve({ data: [] })
        ]);

        if (fcRes.status === 'fulfilled' && fcRes.value.data) {
          const data = fcRes.value.data;
          setMetrics([
            { label: 'Wind', value: `${data.wind_speed_kts ?? '-'} kt`, detail: `${data.wind_dir ?? '--'}° · Verified forecast`, icon: 'wind' },
            { label: 'Visibility', value: data.visibility != null ? `${(data.visibility / 1000).toFixed(1)} km` : '--', detail: (data.visibility ?? 0) >= 8000 ? 'VMC conditions' : 'Reduced visibility', icon: 'visibility' },
            { label: 'Temperature', value: `${data.dry_temp_c ?? '-'}°C`, detail: `Dew point ${data.dew_point_c ?? '--'}°C`, icon: 'temperature' },
            { label: 'Cloud base', value: data.clouds || 'NSC', detail: 'Verified take-off forecast', icon: 'cloud' }
          ]);

          setBriefing([
            { label: 'Departure aerodrome', value: `VCBI · ${data.clouds || 'NSC'} · ${data.wind_dir ?? '--'}°/${data.wind_speed_kts ?? '--'} kt` },
            { label: 'Pressure / Humidity', value: `${data.qnh_hpa ?? '-'} hPa · ${data.rh_percent ?? '-'}% RH` },
            {
              label: 'Valid time (UTC)',
              value: data.target_time
                ? (() => {
                    const raw = String(data.target_time);
                    const iso = raw.endsWith('Z') || /[+-]\d{2}:\d{2}$/.test(raw) ? raw : `${raw}Z`;
                    const d = new Date(iso);
                    return isNaN(d.getTime()) ? raw : d.toUTCString();
                  })()
                : '--'
            },
            { label: 'Duty Meteorologist Remarks', value: data.remarks || 'No significant operational hazards reported' }
          ]);
        }

        if (docsRes.status === 'fulfilled' && Array.isArray(docsRes.value.data)) {
          setRecentDocs(docsRes.value.data.slice(0, 3));
        }
      } catch (err) {
        console.error('Error fetching verified forecast:', err);
      } finally {
        setLoading(false);
      }
    };
    fetchVerifiedData();
  }, [user]);

  return (
    <div className="w-full space-y-6">
      <PageHeading
        eyebrow="Flight operations"
        title="Weather briefing"
        description="Official verified aviation weather guidance published by the VCBI Meteorological Desk."
        aside={<LiveFeedBadge />}
      />

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {forecastStats.map((stat) => (
          <StatCard key={stat.label} {...stat} />
        ))}
      </div>

      <section className="rounded-xl border border-line bg-panel p-5">
        <div className="flex items-start justify-between gap-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-sky-bright">
              Aviation weather briefing
            </p>
            <h2 className="mt-1 text-lg font-bold text-white">VCBI Take-off &amp; Corridor Guidance</h2>
          </div>
          <StatusPill status={metrics.length > 0 ? 'Approved' : 'Pending'} />
        </div>

        <div className="mt-5">
          <RouteDiagram
            origin={{ code: 'VCBI', city: 'Colombo' }}
            destination={{ code: 'WSSS', city: 'Singapore' }}
            caption="Indian Ocean route overview · FL350"
          />
        </div>

        <div className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {loading ? (
            <p className="text-sm text-slate-400">Loading verified metrics...</p>
          ) : metrics.length > 0 ? (
            metrics.map((metric) => <MetricTile key={metric.label} {...metric} />)
          ) : (
            <p className="col-span-full text-sm text-slate-400">
              No verified forecast published yet. Contact Duty Meteorologist at VCBI.
            </p>
          )}
        </div>

        {briefing.length > 0 && (
          <dl className="mt-5 grid gap-3 sm:grid-cols-2 border-t border-line pt-4">
            {briefing.map((row) => (
              <div key={row.label} className="rounded-lg border border-line/60 bg-ink/50 p-3">
                <dt className="text-xs text-slate-400">{row.label}</dt>
                <dd className="mt-1 text-sm font-semibold text-slate-100">{row.value}</dd>
              </div>
            ))}
          </dl>
        )}
      </section>

      <section className="rounded-xl border border-line bg-panel p-5">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 className="text-lg font-bold text-white">My documents</h2>
            <p className="mt-1 text-xs text-subtle">
              Recent official Department of Meteorology briefing PDF packages
            </p>
          </div>
          <Link
            to="/pilot/documents"
            className="text-sm font-semibold text-sky-bright transition-colors duration-150 ease-out hover:text-sky-soft"
          >
            View all documents
          </Link>
        </div>
        <div className="mt-4">
          {recentDocs.length > 0 ? (
            <DocumentsTable documents={recentDocs} />
          ) : (
            <p className="py-6 text-center text-sm text-muted">
              No briefing PDF packages generated yet. Create one in Flight Planning.
            </p>
          )}
        </div>
      </section>
    </div>
  );
}
