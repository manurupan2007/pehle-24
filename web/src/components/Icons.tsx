import type { SVGProps } from "react";

type IconProps = SVGProps<SVGSVGElement> & { size?: number };

function Svg({ size = 20, children, ...rest }: IconProps & { children: React.ReactNode }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      {...rest}
    >
      {children}
    </svg>
  );
}

export const ArrowRight = (p: IconProps) => (
  <Svg {...p}><path d="M5 12h14" /><path d="m13 6 6 6-6 6" /></Svg>
);
export const ArrowLeft = (p: IconProps) => (
  <Svg {...p}><path d="M19 12H5" /><path d="m11 18-6-6 6-6" /></Svg>
);
export const ArrowUpRight = (p: IconProps) => (
  <Svg {...p}><path d="M7 17 17 7" /><path d="M8 7h9v9" /></Svg>
);
export const Check = (p: IconProps) => (
  <Svg {...p} strokeWidth={2.4}><path d="m5 12.5 4.5 4.5L19 7.5" /></Svg>
);
export const CheckCircle = (p: IconProps) => (
  <Svg {...p}><circle cx="12" cy="12" r="9" /><path d="m8.5 12.3 2.4 2.4 4.6-5" /></Svg>
);
export const Phone = (p: IconProps) => (
  <Svg {...p}><path d="M6.6 3.5h2.6l1.5 4-2 1.3a12.5 12.5 0 0 0 6.5 6.5l1.3-2 4 1.5v2.6a2 2 0 0 1-2.2 2A16.5 16.5 0 0 1 4.6 5.7a2 2 0 0 1 2-2.2Z" /></Svg>
);
export const Copy = (p: IconProps) => (
  <Svg {...p}><rect x="9" y="9" width="11" height="11" rx="2.5" /><path d="M5 15V6.5A2.5 2.5 0 0 1 7.5 4H15" /></Svg>
);
export const Lock = (p: IconProps) => (
  <Svg {...p}><rect x="4.5" y="10.5" width="15" height="10" rx="2.5" /><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5" /></Svg>
);
export const Sparkle = (p: IconProps) => (
  <Svg {...p}><path d="M12 3.5 13.9 9l5.6 1.9-5.6 1.9L12 18.5l-1.9-5.7L4.5 10.9 10.1 9 12 3.5Z" /><path d="M18.5 16.5 19.3 19l2.2.8-2.2.8-.8 2.4-.8-2.4-2.2-.8 2.2-.8.8-2.5Z" /></Svg>
);
export const Upload = (p: IconProps) => (
  <Svg {...p}><path d="M12 16V4" /><path d="m7 9 5-5 5 5" /><path d="M4 16.5v1.5A2.5 2.5 0 0 0 6.5 20.5h11a2.5 2.5 0 0 0 2.5-2.5v-1.5" /></Svg>
);
export const Doc = (p: IconProps) => (
  <Svg {...p}><path d="M7 3.5h7l4.5 4.5v11A1.5 1.5 0 0 1 17 20.5H7A1.5 1.5 0 0 1 5.5 19V5A1.5 1.5 0 0 1 7 3.5Z" /><path d="M14 3.5V8h4.5" /><path d="M8.5 12.5h7" /><path d="M8.5 16h5" /></Svg>
);
export const Volume = (p: IconProps) => (
  <Svg {...p}><path d="M4 9.5v5h3.5l4.5 3.5v-12L7.5 9.5H4Z" /><path d="M15.5 9a4.4 4.4 0 0 1 0 6" /><path d="M18 6.5a8 8 0 0 1 0 11" /></Svg>
);
export const Trash = (p: IconProps) => (
  <Svg {...p}><path d="M4.5 7h15" /><path d="M9.5 7V4.8h5V7" /><path d="M6.5 7 7.4 19a1.6 1.6 0 0 0 1.6 1.5h6a1.6 1.6 0 0 0 1.6-1.5L17.5 7" /><path d="M10 11v5.5" /><path d="M14 11v5.5" /></Svg>
);
export const X = (p: IconProps) => (
  <Svg {...p} strokeWidth={2.2}><path d="M6 6l12 12" /><path d="M18 6 6 18" /></Svg>
);
export const Plus = (p: IconProps) => (
  <Svg {...p}><path d="M12 5v14" /><path d="M5 12h14" /></Svg>
);
export const Clock = (p: IconProps) => (
  <Svg {...p}><circle cx="12" cy="12" r="9" /><path d="M12 7v5.2l3.2 2" /></Svg>
);
export const Shield = (p: IconProps) => (
  <Svg {...p}><path d="M12 3.2 19 6v5.7c0 4.3-2.8 7.4-7 9.1-4.2-1.7-7-4.8-7-9.1V6l7-2.8Z" /><path d="m8.7 12.2 2.3 2.3 4.4-4.7" /></Svg>
);
export const Print = (p: IconProps) => (
  <Svg {...p}><path d="M7 8V4h10v4" /><rect x="4" y="8" width="16" height="9" rx="2" /><path d="M7 14h10v6H7z" /></Svg>
);
export const Mail = (p: IconProps) => (
  <Svg {...p}><rect x="3.5" y="5.5" width="17" height="13" rx="2.5" /><path d="m4.5 7.5 7.5 6 7.5-6" /></Svg>
);
export const Info = (p: IconProps) => (
  <Svg {...p}><circle cx="12" cy="12" r="9" /><path d="M12 11v5" /><path d="M12 7.8h.01" /></Svg>
);
export const Alert = (p: IconProps) => (
  <Svg {...p}><path d="M12 4 21 19.5H3L12 4Z" /><path d="M12 10v4" /><path d="M12 16.8h.01" /></Svg>
);
export const Camera = (p: IconProps) => (
  <Svg {...p}><rect x="3.5" y="7" width="17" height="12.5" rx="2.5" /><path d="M9 7l1.3-2.2h3.4L15 7" /><circle cx="12" cy="13" r="3.2" /></Svg>
);
export const Heart = (p: IconProps) => (
  <Svg {...p}><path d="M12 20s-7.5-4.4-7.5-10A4.2 4.2 0 0 1 12 7.4 4.2 4.2 0 0 1 19.5 10c0 5.6-7.5 10-7.5 10Z" /></Svg>
);
export const Refresh = (p: IconProps) => (
  <Svg {...p}><path d="M20 11a8 8 0 0 0-14.6-4.2L4 8.5" /><path d="M4 4.5v4h4" /><path d="M4 13a8 8 0 0 0 14.6 4.2L20 15.5" /><path d="M20 19.5v-4h-4" /></Svg>
);
