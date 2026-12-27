type IconProps = {
  name: string;
  size?: number;
  className?: string;
};

const paths: Record<string, any> = {
  search: <><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></>,
  pin: <><path d="M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 1 1 16 0Z" /><circle cx="12" cy="10" r="2.5" /></>,
  cart: <><circle cx="9" cy="20" r="1.5" /><circle cx="18" cy="20" r="1.5" /><path d="M3 4h2l2.4 11.2a2 2 0 0 0 2 1.6h7.9a2 2 0 0 0 2-1.6L21 8H6" /></>,
  user: <><circle cx="12" cy="8" r="4" /><path d="M4 21a8 8 0 0 1 16 0" /></>,
  home: <><path d="m3 11 9-8 9 8" /><path d="M5 10v10h14V10" /><path d="M9 20v-6h6v6" /></>,
  orders: <><path d="M4 7h16v13H4z" /><path d="M8 7V5a4 4 0 0 1 8 0v2" /><path d="M9 12h6" /></>,
  chat: <><path d="M21 11.5a8.5 8.5 0 0 1-12.6 7.4L3 21l2.1-5.4A8.5 8.5 0 1 1 21 11.5Z" /><path d="M8 10h8M8 14h5" /></>,
  close: <path d="m6 6 12 12M18 6 6 18" />,
  star: <path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2-5.6-3-5.6 3 1.1-6.2L3 9.6l6.2-.9L12 3Z" />,
  plus: <path d="M12 5v14M5 12h14" />,
  minus: <path d="M5 12h14" />,
  logout: <><path d="M9 21H5V3h4" /><path d="m16 17 5-5-5-5M21 12H9" /></>,
  bowl: <><path d="M3 11h18a9 9 0 0 1-18 0Z" /><path d="M8 7c0-2 2-2 2-4M13 7c0-2 2-2 2-4" /></>,
  curry: <><path d="M3 11h18a9 9 0 0 1-18 0Z" /><path d="M8 7c0-2 2-2 2-4M13 7c0-2 2-2 2-4" /></>,
  pizza: <><path d="M4 20 12 3l8 17H4Z" /><path d="M12 3v17" /><circle cx="10" cy="12" r="1" /><circle cx="14" cy="16" r="1" /></>,
  burger: <><path d="M4 10a8 8 0 0 1 16 0H4Z" /><path d="M4 14h16M4 18h16" /><path d="M8 10v4M16 10v4" /></>,
  noodles: <><path d="M4 15h16a8 8 0 0 1-16 0Z" /><path d="M7 11c0-3 2-3 2-6M12 11c0-3 2-3 2-6M17 11c0-3 2-3 2-6" /></>,
  cake: <><path d="M4 20h16v-8H4z" /><path d="M4 12c2-2 3 2 5 0s3 2 5 0 3 2 6 0" /><path d="M12 8V4M12 4c-2-2-2-3 0-3 2 0 2 1 0 3Z" /></>,
  chicken: <><path d="M15 3c3 0 6 3 6 6 0 4-4 6-7 5l-6 6-4-4 6-6c-1-3 1-7 5-7Z" /><path d="m8 16 4-4" /></>,
  store: <><path d="M4 10v10h16V10" /><path d="M3 4h18l1 6a3 3 0 0 1-5 2 3 3 0 0 1-5 0 3 3 0 0 1-5 0 3 3 0 0 1-5-2l1-6Z" /><path d="M9 20v-6h6v6" /></>,
  shield: <><path d="M12 3 4 6v6c0 5 8 9 8 9s8-4 8-9V6l-8-3Z" /><path d="m9 12 2 2 4-4" /></>,
  bolt: <path d="m13 2-9 12h7l-1 8 10-13h-7l1-7Z" />,
  robot: <><rect x="4" y="7" width="16" height="13" rx="3" /><path d="M12 3v4M8 12h.01M16 12h.01M9 16h6" /></>,
  mic: <><rect x="9" y="3" width="6" height="12" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3M8 21h8" /></>,
  speaker: <><path d="M11 5 6 9H3v6h3l5 4V5Z" /><path d="M15 9a4 4 0 0 1 0 6M18 6a8 8 0 0 1 0 12" /></>,
  check: <path d="m5 12 4 4L19 6" />,
};

export function Icon({ name, size = 20, className = "" }: IconProps) {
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
      className={className}
      aria-hidden="true"
    >
      {paths[name] || paths.bowl}
    </svg>
  );
}

export function Logo() {
  return (
    <span className="inline-flex items-center gap-2">
      <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-orange-600 text-white shadow-sm">
        <svg width="24" height="24" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M5 18c2.5-3.5 5-5 7-5s4.5 1.5 7 5"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
          />
          <text x="12" y="11" textAnchor="middle" fontSize="12" fontWeight="800" fill="currentColor">
            ?
          </text>
        </svg>
      </span>

      <span className="hidden text-xl font-black text-stone-900 sm:inline">
        Twiggy <span className="text-orange-600">Genie</span>
      </span>
    </span>
  );
}