import React from 'react';
import { useTheme } from '../../contexts/ThemeContext';

export interface MetarCardProps {
  timeUtc: string;
  date: Date;
  windDir: number | string;
  windSpeed: number;
  visibility: number;
  clouds?: string;
  qnh: number;
  temp: number;
  dew: number;
  rawMetar?: string;
  lastUpdatedText: string;
}

export function MetarCard({
  timeUtc,
  date,
  windDir,
  windSpeed,
  visibility,
  clouds = 'None',
  qnh,
  temp,
  dew,
  rawMetar,
  lastUpdatedText
}: MetarCardProps) {
  const { theme } = useTheme();
  const isDark = theme === 'dark';

  const vis = visibility ?? 0;

  const formatVisibility = (v: number) => {
    if (v == null) return '--';
    if (v >= 9999) return '≥10 km';
    return `${(v / 1000).toFixed(1)} km`;
  };

  const formattedTime = timeUtc ? String(timeUtc).padStart(4, '0') : '0000';
  const safeDate = date instanceof Date && !isNaN(date.getTime()) ? date : new Date();
  const dateStr = safeDate.toLocaleDateString('en-GB', {
    weekday: 'short',
    day: 'numeric',
    month: 'short'
  });

  const formattedWindDir = windDir != null ? String(windDir).padStart(3, '0') : 'VRB';
  const formattedWindSpeed = windSpeed != null ? String(windSpeed).padStart(2, '0') : '00';
  const formattedTemp = temp != null ? Math.round(Number(temp)) : '--';
  const formattedDew = dew != null ? Math.round(Number(dew)) : '--';
  const formattedQnh = qnh != null ? Math.round(Number(qnh)) : '----';

  const generatedMetar =
    rawMetar ||
    `METAR VCBI ${safeDate.getDate().toString().padStart(2, '0')}${formattedTime}Z ${formattedWindDir}${formattedWindSpeed}KT ${vis >= 9999 ? '9999' : visibility ?? 'CAVOK'} ${clouds !== 'N/A' && clouds !== 'None' && clouds ? clouds : 'CAVOK'} ${formattedTemp}/${formattedDew} Q${formattedQnh} NOSIG`;

  const bgImage = isDark ? '/aviation_runway_clouds.jpg' : '/aviation_runway_daylight.jpg';

  return (
    <div className="relative overflow-hidden rounded-2xl bg-panel shadow-lg border border-line">
      <div
        className="absolute inset-0 z-0 bg-cover bg-center opacity-60 transition-all duration-500"
        style={{ backgroundImage: `url(${bgImage})` }}
      />
      <div
        className={`absolute inset-0 z-0 transition-colors duration-500 ${
          isDark
            ? 'bg-gradient-to-t from-[#020617]/95 via-[#0a1b3d]/80 to-[#0e244e]/60'
            : 'bg-gradient-to-t from-slate-900/85 via-slate-900/55 to-slate-900/35'
        }`}
      />

      <div className="relative z-10 p-6">
        <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
          <div>
            <p className="text-yellow-400 font-semibold text-sm mb-1 tracking-wide">
              VCBI · Katunayake · RWY 04/22
            </p>
            <h2
              style={{ color: '#ffffff' }}
              className="text-3xl md:text-4xl font-bold mb-2 drop-shadow-[0_2px_4px_rgba(0,0,0,0.6)]"
            >
              Bandaranaike International
            </h2>
            <p style={{ color: '#e2e8f0' }} className="text-sm">
              {dateStr} · METAR {formattedTime}Z · received {lastUpdatedText}
            </p>
          </div>
        </div>

        <div className="mt-8 rounded-xl p-5 backdrop-blur-md bg-panel/95 border border-line shadow-lg transition-colors duration-300">
          <div className="grid grid-cols-2 md:grid-cols-5 gap-6 mb-6">
            <div>
              <p className="text-sm font-medium mb-1 text-slate-400">Wind</p>
              <p className="text-xl font-bold text-white">
                {windDir != null ? `${windDir}°` : 'VRB'} {windSpeed != null ? `${windSpeed} kt` : '--'}
              </p>
            </div>
            <div>
              <p className="text-sm font-medium mb-1 text-slate-400">Visibility</p>
              <p className="text-xl font-bold text-white">{formatVisibility(visibility)}</p>
            </div>
            <div>
              <p className="text-sm font-medium mb-1 text-slate-400">Ceiling / Clouds</p>
              <p className="text-xl font-bold text-white">
                {clouds === 'N/A' || !clouds ? 'None' : clouds.split(' ')[0]}
              </p>
              {clouds && clouds !== 'N/A' && clouds.split(' ').length > 1 && (
                <p className="text-xs font-mono mt-1 text-slate-400">
                  {clouds.split(' ').slice(1).join(' ')}
                </p>
              )}
            </div>
            <div>
              <p className="text-sm font-medium mb-1 text-slate-400">QNH</p>
              <p className="text-xl font-bold text-white">{qnh != null ? `${qnh} hPa` : '--'}</p>
            </div>
            <div>
              <p className="text-sm font-medium mb-1 text-slate-400">Temp / Dew</p>
              <p className="text-xl font-bold text-white">
                {temp != null ? `${temp}°` : '--'} / {dew != null ? `${dew}°` : '--'}
              </p>
            </div>
          </div>

          <div className="rounded-lg p-3 bg-inset border border-line transition-colors">
            <p className="font-mono text-sm tracking-wide overflow-x-auto whitespace-nowrap text-slate-200">
              {generatedMetar}
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
