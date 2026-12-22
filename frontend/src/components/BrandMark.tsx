import React from "react";

interface BrandMarkProps {
  size?: number;
  variant?: "light" | "dark";
  layout?: "horizontal" | "stacked";
  subtitle?: string;
}

export function BrandMark({
  size = 34,
  variant = "light",
  layout = "horizontal",
  subtitle,
}: BrandMarkProps) {
  const isDark = variant === "dark";

  if (layout === "stacked") {
    const src = isDark ? "/logo-b-clean-full-dark.png" : "/logo-b-clean-full.png";
    const height = Math.max(64, size);
    const width = Math.round(height * (512 / 596));
    return (
      <span className={`brand-mark brand-mark--stacked ${isDark ? "brand-mark--dark" : ""}`}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={src}
          alt="B Clean Invest"
          width={width}
          height={height}
          className="brand-mark__full"
        />
        {subtitle ? <span className="brand-mark__sub">{subtitle}</span> : null}
      </span>
    );
  }

  // Horizontal lockup: official fox-B icon + B CLEAN / INVEST
  const iconHeight = Math.max(24, size);
  const iconWidth = Math.round(iconHeight * (256 / 197));
  const iconSrc = isDark ? "/logo-b-clean-icon-dark.png" : "/logo-b-clean-icon.png";

  return (
    <span className={`brand-mark ${isDark ? "brand-mark--dark" : ""}`}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={iconSrc}
        alt="B Clean Invest"
        width={iconWidth}
        height={iconHeight}
        className="brand-mark__logo"
      />
      <span className="brand-mark__wordmark">
        <span className="brand-mark__title">B CLEAN</span>
        <span className="brand-mark__tagline">INVEST</span>
      </span>
      {subtitle ? (
        <span className="brand-mark__divider">
          <span className="brand-mark__sub">{subtitle}</span>
        </span>
      ) : null}
    </span>
  );
}
