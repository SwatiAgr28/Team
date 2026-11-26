import React from 'react';
import { getConfidenceColor } from '../lib/format';

interface ConfidenceRingProps {
  confidence: number; // 0.0 to 1.0
  size?: number;
  strokeWidth?: number;
  className?: string;
}

export const ConfidenceRing: React.FC<ConfidenceRingProps> = ({
  confidence,
  size = 72,
  strokeWidth = 6,
  className = '',
}) => {
  const safeConfidence = Math.max(0, Math.min(1, confidence || 0));
  const pct = Math.round(safeConfidence * 100);
  const color = getConfidenceColor(safeConfidence);

  const radius = (size - strokeWidth) / 2;
  const circumference = 2 * Math.PI * radius;
  const strokeDashoffset = circumference - (safeConfidence * circumference);

  return (
    <div
      className={`relative inline-flex items-center justify-center ${className}`}
      style={{ width: size, height: size }}
      aria-label={`Confidence score: ${pct}%`}
    >
      <svg width={size} height={size} className="transform -rotate-90">
        {/* Background track */}
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          stroke="#26325A"
          strokeWidth={strokeWidth}
          fill="transparent"
        />
        {/* Progress indicator */}
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          stroke={color}
          strokeWidth={strokeWidth}
          strokeDasharray={circumference}
          strokeDashoffset={strokeDashoffset}
          strokeLinecap="round"
          fill="transparent"
          className="transition-all duration-500 ease-out"
        />
      </svg>
      {/* Center label */}
      <div className="absolute inset-0 flex flex-col items-center justify-center select-none">
        <span className="font-bold text-sm tracking-tight text-text leading-none">{pct}%</span>
        <span className="text-[9px] text-muted tracking-wider uppercase mt-0.5">Conf</span>
      </div>
    </div>
  );
};
