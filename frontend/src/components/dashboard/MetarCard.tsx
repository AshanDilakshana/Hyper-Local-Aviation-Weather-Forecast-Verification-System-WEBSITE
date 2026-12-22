import React from 'react';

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
  const vis = visibility ?? 0;
  const flightCategory = vis >= 8000 ? 'VFR' : vis >= 5000 ? 'MVFR' : 'IFR';
  const flightCategoryColor =
    flightCategory === 'VFR'
      ? 'text-green-700'
      : flightCategory === 'MVFR'
        ? 'text-amber-600'
        : 'text-red-700';
  const flightCategoryIndicator =
    flightCategory === 'VFR'
      ? 'bg-green-700'
      : flightCategory === 'MVFR'
        ? 'bg-amber-600'
        : 'bg-red-700';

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

  return (
    <div className="relative overflow-hidden rounded-2xl bg-slate-800 text-white shadow-lg border border-slate-700">
      <div
        className="absolute inset-0 z-0 bg-cover bg-center opacity-60"
        style={{ backgroundImage: 'url(/aviation_runway_clouds.jpg)' }}
      />
      <div className="absolute inset-0 z-0 bg-gradient-to-t from-slate-900/90 via-slate-800/60 to-slate-800/40" />

      <div className="relative z-10 p-6">
        <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
          <div>
            <p className="text-yellow-500 font-semibold text-sm mb-1 tracking-wide">
              VCBI · Katunayake · RWY 04/22
            </p>
            <h2 className="text-3xl md:text-4xl font-bold mb-2 text-white">Bandaranaike International</h2>
            <p className="text-slate-300 text-sm">
              {dateStr} · METAR {formattedTime}Z · received {lastUpdatedText}
            </p>
          </div>

          <div className="bg-white rounded-xl p-3 flex items-center gap-3 shadow-sm">
            <div className={`w-1.5 h-12 rounded-full ${flightCategoryIndicator}`} />
            <div className="pr-4">
              <p className="text-slate-500 text-xs font-medium uppercase tracking-wider mb-0.5">Flight category now</p>
              <p className={`text-2xl font-bold ${flightCategoryColor}`}>{flightCategory}</p>
            </div>
          </div>
        </div>

        <div className="mt-8 bg-slate-50/95 backdrop-blur-sm rounded-xl p-5 text-slate-900 shadow-inner">
          <div className="grid grid-cols-2 md:grid-cols-5 gap-6 mb-6">
            <div>
              <p className="text-slate-500 text-sm font-medium mb-1">Wind</p>
              <p className="text-xl font-bold">
                {windDir != null ? `${windDir}°` : 'VRB'} {windSpeed != null ? `${windSpeed} kt` : '--'}
              </p>
            </div>
            <div>
              <p className="text-slate-500 text-sm font-medium mb-1">Visibility</p>
              <p className="text-xl font-bold">{formatVisibility(visibility)}</p>
            </div>
            <div>
              <p className="text-slate-500 text-sm font-medium mb-1">Ceiling / Clouds</p>
              <p className="text-xl font-bold">{clouds === 'N/A' || !clouds ? 'None' : clouds.split(' ')[0]}</p>
              {clouds && clouds !== 'N/A' && clouds.split(' ').length > 1 && (
                <p className="text-xs text-slate-500 font-mono mt-1">{clouds.split(' ').slice(1).join(' ')}</p>
              )}
            </div>
            <div>
              <p className="text-slate-500 text-sm font-medium mb-1">QNH</p>
              <p className="text-xl font-bold">{qnh != null ? `${qnh} hPa` : '--'}</p>
            </div>
            <div>
              <p className="text-slate-500 text-sm font-medium mb-1">Temp / Dew</p>
              <p className="text-xl font-bold">
                {temp != null ? `${temp}°` : '--'} / {dew != null ? `${dew}°` : '--'}
              </p>
            </div>
          </div>

          <div className="bg-slate-200/60 rounded-lg p-3">
            <p className="text-slate-700 font-mono text-sm tracking-wide overflow-x-auto whitespace-nowrap">
              {generatedMetar}
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
