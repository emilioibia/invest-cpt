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
  const iconSrc = isDark ? "/logo-b-clean-icon-dark.png" : "/logo-b-clean-icon.png";

  if (layout === "stacked") {
    const iconHeight = Math.max(46, Math.round(size * 0.62));
    const iconWidth = Math.round(iconHeight * (256 / 197));
    return (
      <span className={`brand-mark brand-mark--stacked ${isDark ? "brand-mark--dark" : ""}`}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={iconSrc}
          alt="Bclean Invest"
          width={iconWidth}
          height={iconHeight}
          className="brand-mark__logo"
        />
        <span className="brand-mark__wordmark brand-mark__wordmark--stacked">
          <span className="brand-mark__title brand-mark__title--stacked">Bclean</span>
          <span className="brand-mark__tagline brand-mark__tagline--stacked">INVEST</span>
        </span>
        {subtitle ? <span className="brand-mark__sub">{subtitle}</span> : null}
      </span>
    );
  }

  // Horizontal lockup: official fox-B icon + Bclean / INVEST
  const iconHeight = Math.max(24, size);
  const iconWidth = Math.round(iconHeight * (256 / 197));

  return (
    <span className={`brand-mark ${isDark ? "brand-mark--dark" : ""}`}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={iconSrc}
        alt="Bclean Invest"
        width={iconWidth}
        height={iconHeight}
        className="brand-mark__logo"
      />
      <span className="brand-mark__wordmark">
        <span className="brand-mark__title">Bclean</span>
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
