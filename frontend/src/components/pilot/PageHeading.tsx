import React, { useEffect, useState } from 'react';
import axios from 'axios';
import { API_BASE } from '../../config/api';

interface PageHeadingProps {
  eyebrow: string;
  title: string;
  description: string;
  aside?: React.ReactNode;
}

export function PageHeading({ eyebrow, title, description, aside }: PageHeadingProps) {
  return (
    <div className="flex flex-col gap-4 border-b border-line pb-6 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <p className="text-xs font-semibold uppercase tracking-[0.2em] text-sky-bright">{eyebrow}</p>
        <h1 className="mt-1 text-3xl font-bold -tracking-[0.02em] text-white">{title}</h1>
        <p className="mt-1 text-sm text-subtle">{description}</p>
      </div>
      {aside}
    </div>
  );
}

export function LiveFeedBadge() {
  const [stamp, setStamp] = useState<string>('VCBI Live');

  useEffect(() => {
    axios
      .get(`${API_BASE}/live-metrology/current`)
      .then((res) => {
        if (res.data?.time_utc) {
          const t = String(res.data.time_utc).padStart(4, '0');
          setStamp(`VCBI ${t.slice(0, 2)}:${t.slice(2, 4)} UTC`);
        }
      })
      .catch(() => {
        setStamp('VCBI Live');
      });
  }, []);

  return (
    <div className="inline-flex items-center gap-2 rounded-lg border border-line bg-inset px-4 py-2.5">
      <span className="h-2 w-2 rounded-full bg-ok" aria-hidden="true" />
      <span className="text-xs text-subtle">Live station feed:</span>
      <span className="text-xs font-bold text-bright">{stamp}</span>
    </div>
  );
}
