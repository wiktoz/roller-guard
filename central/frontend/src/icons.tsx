// Ikony liniowe 24x24 w stylu schematów ze sprawozdania (obrys 1.7, zaokrąglone końce).
// Kolor dziedziczą z tekstu (currentColor), rozmiar z klasy, np. "size-5".
import type { ReactNode } from "react";

function Svg({ className = "size-5", children }: { className?: string; children: ReactNode }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.7}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
    >
      {children}
    </svg>
  );
}

type P = { className?: string };

export const BlindIcon = (p: P) => (
  <Svg {...p}>
    <rect x="2.5" y="3" width="19" height="4" rx="1.5" />
    <path d="M4.5 7v9.5h12V7M4.5 10.2h12M4.5 13.4h12M3.5 16.5h14M19.5 7v10.5" />
    <circle cx="19.5" cy="19.5" r="1.3" />
  </Svg>
);

export const GatewayIcon = (p: P) => (
  <Svg {...p}>
    <rect x="3" y="13" width="18" height="8" rx="2" />
    <path d="M12 13V8.5M8.6 6.4a4.8 4.8 0 0 1 6.8 0M6 3.8a8.5 8.5 0 0 1 12 0M7 17h.01M10 17h.01" />
  </Svg>
);

export const ShieldCheckIcon = (p: P) => (
  <Svg {...p}>
    <path d="M12 3l7.5 3v5.5c0 4.6-3.1 8.4-7.5 9.9-4.4-1.5-7.5-5.3-7.5-9.9V6L12 3z" />
    <path d="M8.8 12.2l2.2 2.2 4.4-4.6" />
  </Svg>
);

export const ShieldAlertIcon = (p: P) => (
  <Svg {...p}>
    <path d="M12 3l7.5 3v5.5c0 4.6-3.1 8.4-7.5 9.9-4.4-1.5-7.5-5.3-7.5-9.9V6L12 3z" />
    <path d="M12 8v4.5M12 16h.01" />
  </Svg>
);

export const BellIcon = (p: P) => (
  <Svg {...p}>
    <path d="M6 9.5a6 6 0 0 1 12 0c0 5.5 2.5 7.5 2.5 7.5h-17S6 15 6 9.5z" />
    <path d="M10 20.5a2.2 2.2 0 0 0 4 0" />
  </Svg>
);

export const RadioIcon = (p: P) => (
  <Svg {...p}>
    <circle cx="12" cy="12" r="2" />
    <path d="M8.2 8.2a5.4 5.4 0 0 0 0 7.6M15.8 8.2a5.4 5.4 0 0 1 0 7.6M5.3 5.3a9.5 9.5 0 0 0 0 13.4M18.7 5.3a9.5 9.5 0 0 1 0 13.4" />
  </Svg>
);

export const PulseIcon = (p: P) => (
  <Svg {...p}>
    <path d="M3 12h4l2.5-7 5 14 2.5-7h4" />
  </Svg>
);

export const TerminalIcon = (p: P) => (
  <Svg {...p}>
    <path d="M5 7l5 5-5 5M12.5 17H19" />
  </Svg>
);

export const LockIcon = (p: P) => (
  <Svg {...p}>
    <rect x="5" y="10.5" width="14" height="10" rx="2.5" />
    <path d="M8 10.5V8a4 4 0 0 1 8 0v2.5" />
  </Svg>
);

export const UnlockIcon = (p: P) => (
  <Svg {...p}>
    <rect x="5" y="10.5" width="14" height="10" rx="2.5" />
    <path d="M8 10.5V8a4 4 0 0 1 7.6-1.7" />
  </Svg>
);

export const KeyIcon = (p: P) => (
  <Svg {...p}>
    <circle cx="8" cy="15.5" r="3.8" />
    <path d="M10.8 12.8L19.5 4M16.5 7l2.5 2.5M14.2 9.3l2 2" />
  </Svg>
);

export const LocateIcon = (p: P) => (
  <Svg {...p}>
    <circle cx="12" cy="12" r="3.2" />
    <path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3" />
  </Svg>
);

export const CheckIcon = (p: P) => (
  <Svg {...p}>
    <path d="M5 12.5l4.5 4.5L19 7.5" />
  </Svg>
);

export const LogoutIcon = (p: P) => (
  <Svg {...p}>
    <path d="M14.5 4H18a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3.5M10 16.5l4.5-4.5L10 7.5M14.5 12H3.5" />
  </Svg>
);

export const UserIcon = (p: P) => (
  <Svg {...p}>
    <circle cx="12" cy="8" r="4" />
    <path d="M4.5 20.5c0-4.1 3.4-6.5 7.5-6.5s7.5 2.4 7.5 6.5" />
  </Svg>
);
