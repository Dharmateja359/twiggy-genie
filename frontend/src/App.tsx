import { FormEvent, useEffect, useMemo, useState } from "react";
import Chat from "./Chat";
import { Icon, Logo } from "./icons";
import { api, clearToken, getToken, inr, setToken } from "./api";

type Profile = {
  diet: string;
  allergens: string[];
  city: string;
  budget: number;
  version?: number;
  lat?: number | null;
  lng?: number | null;
  delivery_address?: string | null;
};

type Tab = "home" | "search" | "orders" | "profile";

const CITIES = ["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"];
const DIETS = ["veg", "jain", "eggetarian", "nonveg"];

const CATEGORIES = [
  { name: "All", icon: "bowl", query: "" },
  { name: "Biryani", icon: "bowl", query: "biryani" },
  { name: "South Indian", icon: "curry", query: "dosa" },
  { name: "Chinese", icon: "noodles", query: "noodles" },
  { name: "Desserts", icon: "cake", query: "dessert" },
  { name: "Pizza", icon: "pizza", query: "pizza" },
  { name: "Burger", icon: "burger", query: "burger" },
];

function usePath() {
  const [path, setPath] = useState(() => window.location.pathname);

  useEffect(() => {
    const handler = () => setPath(window.location.pathname);
    window.addEventListener("popstate", handler);
    return () => window.removeEventListener("popstate", handler);
  }, []);

  return path;
}

function navigate(path: string, replace = false) {
  if (replace) {
    window.history.replaceState({}, "", path);
  } else {
    window.history.pushState({}, "", path);
  }

  window.dispatchEvent(new PopStateEvent("popstate"));
  window.scrollTo(0, 0);
}

function VegIcon({ type }: { type: string }) {
  const veg = type === "veg";

  return (
    <span
      className={`inline-flex h-4 w-4 shrink-0 items-center justify-center border ${
        veg ? "border-green-600" : "border-red-600"
      }`}
      title={type}
    >
      <span className={`h-2 w-2 rounded-full ${veg ? "bg-green-600" : "bg-red-600"}`} />
    </span>
  );
}

function AuthScreen({ onAuth }: { onAuth: (token: string) => void }) {
  const [mode, setMode] = useState<"guest" | "login" | "signup">("guest");
  const [city, setCity] = useState("Bengaluru");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);

    try {
      let result: any;

      if (mode === "guest") {
        result = await api("/api/eval/token", {
          method: "POST",
          auth: false,
          body: { city },
        });
      } else if (mode === "login") {
        result = await api("/api/auth/login", {
          method: "POST",
          auth: false,
          body: { email, password },
        });
      } else {
        result = await api("/api/auth/signup", {
          method: "POST",
          auth: false,
          body: {
            email,
            password,
            display_name: displayName,
            city,
          },
        });
      }

      onAuth(result.token);
    } catch (caught: any) {
      setError(caught?.message || "Something went wrong");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-h-screen bg-white lg:grid lg:grid-cols-2">
      <div className="relative hidden overflow-hidden bg-gradient-to-br from-orange-500 via-orange-600 to-red-500 p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <div>
          <Logo />
          <p className="mt-2 text-orange-50">Your food. Your mood. Your Genie.</p>
        </div>

        <div>
          <Icon name="bowl" size={120} />
          <h1 className="mt-6 max-w-md text-4xl font-black leading-tight">
            Good food is just a few taps away.
          </h1>
          <p className="mt-4 max-w-md text-orange-50">
            Discover dishes, chat with Genie, and track your order - all in one place.
          </p>
        </div>

        <div className="flex flex-wrap gap-3 text-sm text-orange-50">
          <span className="inline-flex items-center gap-1 rounded-full bg-white/15 px-3 py-1">
            <Icon name="shield" size={14} /> Safe ordering
          </span>
          <span className="inline-flex items-center gap-1 rounded-full bg-white/15 px-3 py-1">
            <Icon name="bolt" size={14} /> Fast delivery
          </span>
          <span className="inline-flex items-center gap-1 rounded-full bg-white/15 px-3 py-1">
            <Icon name="robot" size={14} /> AI powered
          </span>
        </div>
      </div>

      <div className="flex min-h-screen items-center justify-center px-5 py-10">
        <div className="w-full max-w-md">
          <div className="mb-8 lg:hidden">
            <Logo />
            <p className="text-sm text-stone-500">Your food. Your mood. Your Genie.</p>
          </div>

          <div className="mb-6 flex rounded-xl bg-stone-100 p-1">
            {(["guest", "login", "signup"] as const).map((item) => (
              <button
                key={item}
                type="button"
                onClick={() => {
                  setMode(item);
                  setError(null);
                }}
                className={`flex-1 rounded-lg px-3 py-2 text-sm font-semibold capitalize ${
                  mode === item ? "bg-white text-orange-600 shadow" : "text-stone-500"
                }`}
              >
                {item}
              </button>
            ))}
          </div>

          <h2 className="text-2xl font-black">
            {mode === "guest"
              ? "Continue as guest"
              : mode === "login"
                ? "Welcome back"
                : "Create your account"}
          </h2>

          <p className="mt-1 text-sm text-stone-500">
            {mode === "guest"
              ? "Choose your city to continue."
              : "Login to see your saved profile and orders."}
          </p>

          <form onSubmit={submit} className="mt-6 space-y-4">
            {mode === "signup" && (
              <label className="block text-sm font-semibold">
                Name
                <input
                  className="input mt-1"
                  value={displayName}
                  onChange={(event) => setDisplayName(event.target.value)}
                  placeholder="Your name"
                />
              </label>
            )}

            {mode !== "guest" && (
              <>
                <label className="block text-sm font-semibold">
                  Email
                  <input
                    className="input mt-1"
                    type="email"
                    value={email}
                    onChange={(event) => setEmail(event.target.value)}
                    placeholder="you@example.com"
                    required
                  />
                </label>

                <label className="block text-sm font-semibold">
                  Password
                  <input
                    className="input mt-1"
                    type="password"
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    placeholder="At least 10 characters"
                    minLength={10}
                    required
                  />
                </label>
              </>
            )}

            <label className="block text-sm font-semibold">
              City
              <select
                className="input mt-1"
                value={city}
                onChange={(event) => setCity(event.target.value)}
              >
                {CITIES.map((item) => (
                  <option key={item}>{item}</option>
                ))}
              </select>
            </label>

            {error && (
              <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700" role="alert">
                {error}
              </p>
            )}

            <button type="submit" className="btn-primary w-full" disabled={busy}>
              {busy
                ? "Please wait..."
                : mode === "guest"
                  ? "Continue as guest"
                  : mode === "login"
                    ? "Login"
                    : "Create account"}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}

function Header({
  city,
  onCityChange,
  query,
  onQueryChange,
  onSearch,
  cartCount,
  onCart,
  onProfile,
  onLogout,
}: {
  city: string;
  onCityChange: (city: string) => void;
  query: string;
  onQueryChange: (query: string) => void;
  onSearch: (event: FormEvent) => void;
  cartCount: number;
  onCart: () => void;
  onProfile: () => void;
  onLogout: () => void;
}) {
  return (
    <header className="sticky top-0 z-30 border-b border-orange-100 bg-white/95 backdrop-blur">
      <div className="mx-auto flex max-w-7xl items-center gap-3 px-4 py-3 sm:px-6">
        <button
          type="button"
          onClick={() => navigate("/home")}
          className="flex items-center gap-2"
          aria-label="Twiggy Genie home"
        >
          <Logo />
        </button>

        <div className="hidden items-center gap-1 rounded-lg bg-orange-50 px-3 py-2 text-sm sm:flex">
          <Icon name="pin" size={16} />
          <select
            value={city}
            onChange={(event) => onCityChange(event.target.value)}
            className="bg-transparent font-semibold outline-none"
          >
            {CITIES.map((item) => (
              <option key={item}>{item}</option>
            ))}
          </select>
        </div>

        <form onSubmit={onSearch} className="hidden min-w-0 flex-1 md:block">
          <div className="search-shell">
            <Icon name="search" size={18} className="search-shell-icon" />
            <input
              className="search-shell-input"
              aria-label="Search dishes and cuisines"
              value={query}
              onChange={(event) => onQueryChange(event.target.value)}
              placeholder="Search for dishes, cuisines..."
            />
          </div>
        </form>

        <button
          type="button"
          onClick={onCart}
          className="relative inline-flex items-center gap-1 rounded-xl bg-orange-50 px-3 py-2 text-sm font-bold text-orange-700"
        >
          <Icon name="cart" size={18} />
          Cart
          {cartCount > 0 && (
            <span className="absolute -right-2 -top-2 flex h-5 min-w-5 items-center justify-center rounded-full bg-orange-600 px-1 text-xs text-white">
              {cartCount}
            </span>
          )}
        </button>

        <button
          type="button"
          onClick={onProfile}
          className="rounded-full bg-stone-100 px-3 py-2 text-sm font-semibold"
        >
          <Icon name="user" size={18} />
        </button>

        <button
          type="button"
          onClick={onLogout}
          className="hidden text-sm text-stone-500 sm:block"
        >
          Log out
        </button>
      </div>

      <form onSubmit={onSearch} className="px-4 pb-3 md:hidden">
        <input
          className="input"
          value={query}
          onChange={(event) => onQueryChange(event.target.value)}
          placeholder="Search for dishes, cuisines..."
        />
      </form>
    </header>
  );
}

function BottomNav({
  tab,
  setTab,
  cartCount,
  onCart,
}: {
  tab: Tab;
  setTab: (tab: Tab) => void;
  cartCount: number;
  onCart: () => void;
}) {
  const items = [
    { id: "home", label: "Home", icon: "home" },
    { id: "search", label: "Search", icon: "search" },
    { id: "cart", label: "Cart", icon: "cart" },
    { id: "orders", label: "Orders", icon: "orders" },
    { id: "profile", label: "Profile", icon: "user" },
  ] as const;

  return (
    <nav className="fixed bottom-0 left-0 right-0 z-30 border-t border-stone-100 bg-white lg:hidden">
      <div className="grid grid-cols-5">
        {items.map((item) => (
          <button
            key={item.id}
            type="button"
            onClick={() => item.id === "cart" ? onCart() : setTab(item.id)}
            className={`flex flex-col items-center gap-1 py-2 text-xs font-semibold ${
              tab === item.id ? "text-orange-600" : "text-stone-400"
            }`}
          >
            <span className="relative">
              <Icon name={item.icon} size={22} />
              {item.id === "cart" && cartCount > 0 && (
                <span className="absolute -right-2 -top-1 rounded-full bg-orange-600 px-1 text-[10px] text-white">
                  {cartCount}
                </span>
              )}
            </span>
            {item.label}
          </button>
        ))}
      </div>
    </nav>
  );
}

function RestaurantCard({ restaurant, onClick }: { restaurant: any; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="group overflow-hidden rounded-2xl bg-white text-left shadow-sm ring-1 ring-stone-100 transition hover:-translate-y-0.5 hover:shadow-md"
    >
      <div className="relative flex h-32 items-center justify-center bg-gradient-to-br from-orange-100 to-red-100 text-orange-600">
        <Icon name="store" size={56} />
        <span className="absolute left-3 top-3 rounded-lg bg-white/90 px-2 py-1 text-xs font-bold text-green-700">
          Rating {restaurant.rating ?? "-"}
        </span>
      </div>

      <div className="p-3">
        <h3 className="truncate font-bold">{restaurant.name}</h3>
        <p className="truncate text-xs text-stone-500">
          {restaurant.cuisine || "Multi-cuisine"} - {restaurant.city}
        </p>

        <div className="mt-2 flex items-center justify-between text-xs">
          <span className="font-semibold text-stone-600">
            ~{restaurant.eta_minutes ?? restaurant.travel_minutes ?? 30} min
          </span>
          <span className={restaurant.is_open ? "text-green-600" : "text-red-500"}>
            {restaurant.is_open ? "Open" : "Closed"}
          </span>
        </div>
      </div>
    </button>
  );
}

function DishCard({ dish, onAdd }: { dish: any; onAdd: (id: string, quantity: number) => void }) {
  const [quantity, setQuantity] = useState(1);

  return (
    <article className="flex flex-col overflow-hidden rounded-2xl bg-white shadow-sm ring-1 ring-stone-100">
      <div className="relative flex h-32 items-center justify-center bg-gradient-to-br from-amber-50 to-orange-100 text-orange-600">
        <Icon name={dish.veg_type === "veg" ? "bowl" : "chicken"} size={56} />
        <span className="absolute left-3 top-3 flex items-center gap-1 rounded-lg bg-white/90 px-2 py-1 text-xs font-bold">
          <VegIcon type={dish.veg_type} />
          {dish.veg_type}
        </span>
      </div>

      <div className="flex flex-1 flex-col p-3">
        <h3 className="truncate font-bold">{dish.name}</h3>
        <p className="truncate text-xs text-stone-500">
          {dish.restaurant_name || dish.restaurant?.name || ""}
          {dish.cuisine ? ` - ${dish.cuisine}` : ""}
        </p>

        <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-stone-500">
          <span>Rating {dish.rating ?? "-"}</span>
          <span>-</span>
          <span>~{dish.estimated_delivery_minutes} min</span>
          <span>-</span>
          <span>Spice {dish.spice_level}/5</span>
        </div>

        <div className="mt-auto flex items-center justify-between gap-2 pt-3">
          <span className="font-black text-stone-900">{inr(dish.price)}</span>

          <div className="flex items-center gap-1">
            <input
              type="number"
              min={1}
              max={10}
              value={quantity}
              onChange={(event) =>
                setQuantity(Math.max(1, Math.min(10, Number(event.target.value) || 1)))
              }
              className="w-14 rounded-lg border border-stone-200 px-2 py-1 text-center text-sm"
            />
            <button
              type="button"
              onClick={() => onAdd(dish.id, quantity)}
              className="btn-primary px-3 py-1.5 text-sm"
            >
              Add
            </button>
          </div>
        </div>
      </div>
    </article>
  );
}

function Home({
  city,
  category,
  onCategory,
  restaurants,
  dishes,
  dataLoading,
  onRestaurant,
  onAdd,
  onSeeAll,
  onChat,
}: {
  city: string;
  category: string;
  onCategory: (name: string, query: string) => void;
  restaurants: any[];
  dishes: any[];
  dataLoading: boolean;
  onRestaurant: (restaurant: any) => void;
  onAdd: (id: string, quantity: number) => void;
  onSeeAll: () => void;
  onChat: () => void;
}) {
  return (
    <div className="space-y-7">
      <section className="relative overflow-hidden rounded-3xl bg-gradient-to-r from-orange-500 to-red-500 p-6 text-white shadow-lg sm:p-8">
        <div className="relative z-10 max-w-xl">
          <p className="text-sm font-semibold text-orange-50">Delivering happiness in {city}</p>
          <h1 className="mt-2 text-3xl font-black leading-tight sm:text-4xl">
            Hungry? Genie knows exactly what you need.
          </h1>
          <p className="mt-3 text-sm text-orange-50">
            Search dishes, ask Genie, add to cart and track your order.
          </p>
          <button
            type="button"
            onClick={() => navigate("/orders")}
            className="mt-5 mr-3 inline-flex items-center gap-2 rounded-xl bg-white px-5 py-3 font-bold text-orange-600 shadow"
          >
            <Icon name="orders" size={18} />
            My orders
          </button>
          <button
            type="button"
            onClick={onChat}
            className="mt-5 inline-flex items-center gap-2 rounded-xl bg-white px-5 py-3 font-bold text-orange-600 shadow"
          >
            <Icon name="chat" size={18} />
            Ask Genie
          </button>
        </div>
        <div className="absolute -right-6 -top-6 opacity-25">
          <Icon name="pizza" size={150} />
        </div>
      </section>

      <section>
        <h2 className="mb-3 text-xl font-black">What are you craving?</h2>
        <div className="no-scrollbar flex gap-3 overflow-x-auto pb-2">
          {CATEGORIES.map((item) => (
            <button
              key={item.name}
              type="button"
              onClick={() => onCategory(item.name, item.query)}
              className={`flex min-w-[86px] flex-col items-center gap-2 rounded-2xl border px-4 py-3 transition ${
                category === item.name ? "border-orange-300 bg-orange-50" : "border-stone-100 bg-white"
              }`}
            >
              <Icon name={item.icon} size={30} />
              <span className="text-xs font-bold">{item.name}</span>
            </button>
          ))}
        </div>
      </section>

      <section>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-xl font-black">Top restaurants near you</h2>
          <button type="button" onClick={onSeeAll} className="text-sm font-bold text-orange-600">
            See all
          </button>
        </div>

        {dataLoading ? (
          <EmptyState text="Loading restaurants..." />
        ) : restaurants.length === 0 ? (
          <EmptyState icon="store" title="No restaurants found" text="Try changing your city." />
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {restaurants.slice(0, 8).map((restaurant) => (
              <RestaurantCard
                key={restaurant.id}
                restaurant={restaurant}
                onClick={() => onRestaurant(restaurant)}
              />
            ))}
          </div>
        )}
      </section>

      <section>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-xl font-black">Genie picks for you</h2>
          <button type="button" onClick={onSeeAll} className="text-sm font-bold text-orange-600">
            See all
          </button>
        </div>

        {dataLoading ? (
          <EmptyState text="Finding delicious options..." />
        ) : dishes.length === 0 ? (
          <EmptyState title="No dishes found" text="Try another category or search." />
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {dishes.slice(0, 8).map((dish) => (
              <DishCard key={dish.id} dish={dish} onAdd={onAdd} />
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function Search({
  query,
  setQuery,
  onSubmit,
  dishes,
  onAdd,
  loading,
}: {
  query: string;
  setQuery: (query: string) => void;
  onSubmit: (event: FormEvent) => void;
  dishes: any[];
  onAdd: (id: string, quantity: number) => void;
  loading: boolean;
}) {
  return (
    <div className="space-y-5">
      <form onSubmit={onSubmit}>
        <div className="search-shell search-shell-lg">
          <Icon name="search" size={20} className="search-shell-icon" />
          <input
            className="search-shell-input"
            aria-label="Search dishes"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search biryani, dosa, pizza..."
          />
        </div>
      </form>

      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-black">Search results</h1>
        <span className="text-sm text-stone-500">{dishes.length} dishes</span>
      </div>

      {loading ? (
        <EmptyState text="Finding delicious options..." />
      ) : dishes.length === 0 ? (
        <EmptyState title="No dishes found" text="Try another search or category." />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {dishes.map((dish) => (
            <DishCard key={dish.id} dish={dish} onAdd={onAdd} />
          ))}
        </div>
      )}
    </div>
  );
}

function OrdersPanel({ orders, onTrack }: { orders: any[]; onTrack: (id: string) => void }) {
  if (!orders.length) {
    return (
      <EmptyState
        icon="orders"
        title="No orders yet"
        text="Your orders will appear here after checkout."
      />
    );
  }

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-black">Your orders</h1>

      {orders.map((order) => {
        const items = order.items || order.order_items || [];

        return (
          <article key={order.id} className="card p-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 className="font-black">
                  {order.restaurant_name || order.restaurant?.name || "Order"}
                </h2>
                <p className="text-xs text-stone-500">
                  {order.id} - {new Date(order.placed_at || order.created_at).toLocaleString()}
                </p>
              </div>

              <span className="rounded-full bg-orange-50 px-3 py-1 text-xs font-bold text-orange-700">
                {order.status}
              </span>
            </div>

            <div className="mt-3 space-y-1 text-sm text-stone-600">
              {items.map((item: any, index: number) => (
                <div key={index} className="flex justify-between gap-3">
                  <span>{item.quantity} x {item.name}</span>
                  <span>{inr(item.line_total || item.unit_price * item.quantity)}</span>
                </div>
              ))}
            </div>

            <div className="mt-3 flex items-center justify-between border-t pt-3">
              <span className="font-black">Total {inr(order.total)}</span>
              <button
                type="button"
                onClick={() => onTrack(order.id)}
                className="btn-ghost text-sm"
              >
                Track order
              </button>
            </div>
          </article>
        );
      })}
    </div>
  );
}

function ProfilePanel({ profile, onSave }: { profile: Profile; onSave: (profile: Profile) => Promise<void> }) {
  const [diet, setDiet] = useState(profile.diet || "veg");
  const [city, setCity] = useState(profile.city || "Bengaluru");
  const [budget, setBudget] = useState(profile.budget || 500);
  const [allergens, setAllergens] = useState((profile.allergens || []).join(", "));
  const [address, setAddress] = useState(profile.delivery_address || "");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setDiet(profile.diet || "veg");
    setCity(profile.city || "Bengaluru");
    setBudget(profile.budget || 500);
    setAllergens((profile.allergens || []).join(", "));
    setAddress(profile.delivery_address || "");
  }, [profile]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setSaving(true);

    try {
      await onSave({
        diet,
        city,
        budget: Number(budget),
        allergens: allergens
          .split(",")
          .map((value) => value.trim())
          .filter(Boolean),
        delivery_address: address,
      });
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="mx-auto max-w-2xl space-y-5">
      <h1 className="text-2xl font-black">Your profile</h1>

      <form onSubmit={submit} className="card space-y-4 p-5">
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block text-sm font-semibold">
            Diet
            <select
              className="input mt-1"
              value={diet}
              onChange={(event) => setDiet(event.target.value)}
            >
              {DIETS.map((item) => (
                <option key={item} value={item}>{item}</option>
              ))}
            </select>
          </label>

          <label className="block text-sm font-semibold">
            City
            <select
              className="input mt-1"
              value={city}
              onChange={(event) => setCity(event.target.value)}
            >
              {CITIES.map((item) => (
                <option key={item}>{item}</option>
              ))}
            </select>
          </label>
        </div>

        <label className="block text-sm font-semibold">
          Budget (Rs)
          <input
            className="input mt-1"
            type="number"
            min={1}
            value={budget}
            onChange={(event) => setBudget(Number(event.target.value))}
          />
        </label>

        <label className="block text-sm font-semibold">
          Avoid allergens (comma separated)
          <input
            className="input mt-1"
            value={allergens}
            onChange={(event) => setAllergens(event.target.value)}
            placeholder="peanut, tree_nut"
          />
        </label>

        <label className="block text-sm font-semibold">
          Delivery address
          <input
            className="input mt-1"
            value={address}
            onChange={(event) => setAddress(event.target.value)}
            placeholder="House, street, area"
          />
        </label>

        <button type="submit" className="btn-primary w-full" disabled={saving}>
          {saving ? "Saving..." : "Save and continue"}
        </button>
      </form>
    </div>
  );
}

function CartDrawer({
  cart,
  onClose,
  onUpdate,
  onRemove,
  onCheckout,
}: {
  cart: any;
  onClose: () => void;
  onUpdate: (id: number, quantity: number) => void;
  onRemove: (id: number) => void;
  onCheckout: () => void;
}) {
  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/40 animate-fade-in"
      onClick={onClose}
    >
      <aside
        className="h-full w-full max-w-md overflow-y-auto bg-white p-5 shadow-2xl animate-slide-up"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-center justify-between">
          <h2 className="text-2xl font-black">Your cart</h2>
          <button type="button" onClick={onClose} className="rounded-full bg-stone-100 px-3 py-1">
            <Icon name="close" size={18} />
          </button>
        </div>

        {!cart?.items?.length ? (
          <EmptyState
            icon="cart"
            title="Your cart is empty"
            text="Add something delicious to get started."
          />
        ) : (
          <>
            <p className="mt-1 text-sm text-stone-500">
              {cart.restaurant?.name || cart.restaurant_name || cart.restaurant || ""}
            </p>

            <div className="mt-5 space-y-4">
              {cart.items.map((item: any) => (
                <div key={item.id} className="flex items-start justify-between gap-3 border-b pb-4">
                  <div>
                    <h3 className="font-bold">{item.name || item.dish_name}</h3>
                    <p className="text-sm text-stone-500">{inr(item.unit_price)} each</p>
                  </div>

                  <div className="flex flex-wrap items-center justify-end gap-2">
                    <button
                      type="button"
                      onClick={() => onUpdate(item.id, item.quantity - 1)}
                      disabled={item.quantity <= 1}
                      className="h-8 w-8 rounded-lg border"
                    >
                      <Icon name="minus" size={14} />
                    </button>

                    <span className="w-6 text-center font-bold">{item.quantity}</span>

                    <button
                      type="button"
                      onClick={() => onUpdate(item.id, item.quantity + 1)}
                      className="h-8 w-8 rounded-lg border"
                    >
                      <Icon name="plus" size={14} />
                    </button>

                    <button
                      type="button"
                      onClick={() => onRemove(item.id)}
                      className="ml-1 text-xs text-red-500"
                    >
                      Remove
                    </button>
                  </div>
                </div>
              ))}
            </div>

            <div className="mt-5 space-y-2 text-sm">
              <div className="flex justify-between">
                <span>Subtotal</span>
                <span>{inr(cart.subtotal)}</span>
              </div>
              <div className="flex justify-between">
                <span>Delivery fee</span>
                <span>{inr(cart.delivery_fee)}</span>
              </div>
              <div className="flex justify-between border-t pt-2 text-lg font-black">
                <span>Total</span>
                <span>{inr(cart.total)}</span>
              </div>
            </div>

            <button
              type="button"
              onClick={onCheckout}
              className="btn-primary mt-5 w-full py-3 text-lg"
            >
              Proceed to checkout
            </button>
          </>
        )}
      </aside>
    </div>
  );
}

function RestaurantModal({
  restaurant,
  menu,
  loading,
  onClose,
  onAdd,
}: {
  restaurant: any;
  menu: any[];
  loading: boolean;
  onClose: () => void;
  onAdd: (id: string, quantity: number) => void;
}) {
  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/40 animate-fade-in sm:items-center sm:p-4"
      onClick={onClose}
    >
      <div
        className="max-h-[90vh] w-full max-w-3xl overflow-y-auto rounded-t-3xl bg-white p-5 shadow-2xl animate-slide-up sm:rounded-3xl"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 className="text-2xl font-black">{restaurant.name}</h2>
            <p className="text-sm text-stone-500">
              {restaurant.cuisine || "Multi-cuisine"} - {restaurant.city}
            </p>
          </div>

          <button type="button" onClick={onClose} className="rounded-full bg-stone-100 px-3 py-1">
            <Icon name="close" size={18} />
          </button>
        </div>

        <div className="mt-5">
          {loading ? (
            <EmptyState text="Loading menu..." />
          ) : menu.length === 0 ? (
            <EmptyState title="No dishes available" text="Please try another restaurant." />
          ) : (
            <div className="grid gap-4 sm:grid-cols-2">
              {menu.map((dish) => (
                <DishCard key={dish.id} dish={dish} onAdd={onAdd} />
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function TrackingModal({ tracking, onClose }: { tracking: any; onClose: () => void }) {
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 animate-fade-in"
      onClick={onClose}
    >
      <div
        className="w-full max-w-lg rounded-3xl bg-white p-5 shadow-2xl animate-slide-up"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-center justify-between">
          <h2 className="text-2xl font-black">Track order</h2>
          <button type="button" onClick={onClose} className="rounded-full bg-stone-100 px-3 py-1">
            <Icon name="close" size={18} />
          </button>
        </div>

        <p className="mt-1 text-sm text-stone-500">{tracking.id}</p>

        <div className="mt-5 space-y-4">
          {(tracking.timeline || []).map((event: any, index: number) => (
            <div key={index} className="flex gap-3">
              <div className="flex flex-col items-center">
                <span className="h-3 w-3 rounded-full bg-orange-500" />
                {index < tracking.timeline.length - 1 && (
                  <span className="h-10 w-0.5 bg-orange-200" />
                )}
              </div>

              <div>
                <p className="font-bold">{event.status}</p>
                <p className="text-xs text-stone-500">
                  {new Date(event.at).toLocaleString()}
                  {event.note ? ` - ${event.note}` : ""}
                </p>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function ChatPanel({
  onClose,
  onCartChange,
  onOrder,
  onAdd,
  profile,
}: {
  onClose: () => void;
  onCartChange: () => void;
  onOrder: (id: string) => void;
  onAdd: (id: string, quantity: number) => void;
  profile: Profile | null;
}) {
  return (
    <div
      className="fixed inset-0 z-[70] bg-stone-50 animate-fade-in"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label="Genie full-screen chat"
    >
      <div
        className="mx-auto flex h-full w-full flex-col bg-white p-3 shadow-xl sm:p-5"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="mb-3 flex items-center justify-between border-b border-stone-100 pb-3">
          <div>
            <h2 className="text-xl font-black">Genie chat</h2>
            <p className="text-xs text-stone-500">
              Ask for dishes, add items, checkout
            </p>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="flex h-10 w-10 items-center justify-center rounded-full bg-stone-100 text-stone-600 hover:bg-stone-200"
            aria-label="Close chat"
          >
            <Icon name="close" size={20} />
          </button>
        </div>

        <div className="min-h-0 flex-1 [&>section]:h-full">
          <Chat
            onCartChange={onCartChange}
            onOrder={onOrder}
            onAdd={onAdd}
            profile={profile}
          />
        </div>
      </div>
    </div>
  );
}

function EmptyState({
  icon = "bowl",
  title,
  text,
}: {
  icon?: string;
  title?: string;
  text: string;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-2xl bg-white px-6 py-12 text-center ring-1 ring-stone-100">
      <Icon name={icon} size={48} />
      {title && <h3 className="mt-3 text-lg font-black">{title}</h3>}
      <p className="mt-1 text-sm text-stone-500">{text}</p>
    </div>
  );
}

function Splash() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-orange-500 to-red-500 text-white">
      <div className="text-center">
        <Icon name="bowl" size={64} />
        <h1 className="mt-4 text-3xl font-black">Twiggy Genie</h1>
        <p className="mt-2 text-orange-50">Loading your delicious experience...</p>
      </div>
    </div>
  );
}

export default function App() {
  const [token, setTokenState] = useState<string>(() => getToken());
  const [loading, setLoading] = useState(true);
  const [user, setUser] = useState<any>(null);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [city, setCity] = useState("Bengaluru");
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("All");
  const [restaurants, setRestaurants] = useState<any[]>([]);
  const [dishes, setDishes] = useState<any[]>([]);
  const [cart, setCart] = useState<any>(null);
  const [orders, setOrders] = useState<any[]>([]);
  const [selectedRestaurant, setSelectedRestaurant] = useState<any>(null);
  const [menu, setMenu] = useState<any[]>([]);
  const [menuLoading, setMenuLoading] = useState(false);
  const [tracking, setTracking] = useState<any>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [dataLoading, setDataLoading] = useState(false);
  const [profileComplete, setProfileComplete] = useState<boolean>(
    () => localStorage.getItem("twiggy_profile_complete") === "true"
  );

  const pathname = usePath();

  const tab: Tab = useMemo<Tab>(() => {
    if (pathname.startsWith("/search")) return "search";
    if (pathname.startsWith("/orders")) return "orders";
    if (pathname.startsWith("/profile")) return "profile";
    return "home";
  }, [pathname]);

  const setTab = (next: Tab) => {
    navigate(next === "home" ? "/home" : `/${next}`);
  };

  const cartOpen = pathname === "/cart";
  const chatOpen = pathname === "/chat";

  const cartCount = useMemo(
    () =>
      cart?.items?.reduce(
        (sum: number, item: any) => sum + Number(item.quantity || 0),
        0
      ) || 0,
    [cart]
  );

  function notify(message: string) {
    setToast(message);
    window.setTimeout(() => setToast(null), 3200);
  }

  async function refreshCart() {
    const result = await api("/api/cart");
    setCart(result);
  }

  async function refreshOrders() {
    const result = await api("/api/orders");
    setOrders(result.items || []);
  }

  async function refreshRestaurants(currentCity = city) {
    const params = new URLSearchParams({ limit: "20" });
    if (currentCity) params.set("city", currentCity);

    const result = await api(`/api/restaurants?${params.toString()}`);
    setRestaurants(result.items || []);
  }

  async function refreshDishes(searchQuery = "", currentCity = city) {
    const params = new URLSearchParams({ limit: "24" });
    if (searchQuery.trim()) params.set("q", searchQuery.trim());
    if (currentCity) params.set("city", currentCity);

    const result = await api(`/api/dishes?${params.toString()}`);
    setDishes(result.items || []);
  }

  useEffect(() => {
    if (!token && pathname !== "/login") {
      navigate("/login", true);
      return;
    }

    if (!token) return;

    if (!profileComplete && pathname !== "/profile") {
      navigate("/profile", true);
      return;
    }

    if (pathname === "/" || pathname === "/login") {
      navigate("/home", true);
    }
  }, [token, pathname, profileComplete]);

  useEffect(() => {
    let active = true;

    async function initialise() {
      if (!token) {
        setLoading(false);
        return;
      }

      setDataLoading(true);

      try {
        const me = await api("/api/auth/me");
        if (!active) return;

        setUser(me.user);
        setProfile(me.profile);

        const currentCity = me.profile?.city || "Bengaluru";
        setCity(currentCity);

        await Promise.all([
          refreshCart(),
          refreshOrders(),
          refreshRestaurants(currentCity),
          refreshDishes("", currentCity),
        ]);
      } catch (caught: any) {
        if (caught?.status === 401) {
          clearToken();
          localStorage.removeItem("twiggy_profile_complete");
          setProfileComplete(false);
          setTokenState("");
        }
      } finally {
        if (active) {
          setLoading(false);
          setDataLoading(false);
        }
      }
    }

    void initialise();

    return () => {
      active = false;
    };
  }, [token]);

  function handleAuth(newToken: string) {
    setToken(newToken);
    setTokenState(newToken);
    setProfileComplete(false);
    localStorage.setItem("twiggy_profile_complete", "false");
    setLoading(true);
    navigate("/profile");
  }

  function logout() {
    clearToken();
    localStorage.removeItem("twiggy_profile_complete");
    setProfileComplete(false);
    setTokenState("");
    setUser(null);
    setProfile(null);
    setCart(null);
    setOrders([]);
    setRestaurants([]);
    setDishes([]);
    navigate("/login", true);
  }

  async function addToCart(dishId: string, quantity = 1) {
    try {
      await api("/api/cart/items", {
        method: "POST",
        body: { dish_id: dishId, quantity },
      });

      await refreshCart();
      notify("Added to cart");
    } catch (caught: any) {
      notify(caught?.message || "Could not add item");
    }
  }

  async function updateCartItem(id: number, quantity: number) {
    if (quantity < 1) return;

    try {
      await api(`/api/cart/items/${id}`, {
        method: "PATCH",
        body: { quantity },
      });
      await refreshCart();
    } catch (caught: any) {
      notify(caught?.message || "Could not update cart");
    }
  }

  async function removeCartItem(id: number) {
    try {
      await api(`/api/cart/items/${id}`, { method: "DELETE" });
      await refreshCart();
    } catch (caught: any) {
      notify(caught?.message || "Could not remove item");
    }
  }

  async function checkout() {
    try {
      const preview = await api("/api/orders/preview", { method: "POST" });

      const lines = (preview.items || [])
        .map((item: any) => `${item.quantity} x ${item.name}`)
        .join("\n");

      const confirmed = window.confirm(
        `Review your order\n\n${lines}\n\n` +
          `Subtotal: ${inr(preview.subtotal)}\n` +
          `Delivery: ${inr(preview.delivery_fee)}\n` +
          `Total: ${inr(preview.total)}\n\n` +
          `Place order?`
      );

      if (!confirmed) return;

      let result: any = await api("/api/orders", {
        method: "POST",
        body: { confirmation_id: preview.confirmation_id },
      });

      if (result.requires_renewed_approval) {
        const secondConfirmation = window.confirm(
          `This is a high-value order of ${inr(preview.total)}.\n\n` +
            `Please confirm a second time to place it.`
        );

        if (!secondConfirmation) return;

        result = await api("/api/orders", {
          method: "POST",
          body: {
            confirmation_id: preview.confirmation_id,
            renewal_id: result.renewal_id,
          },
        });
      }

      navigate("/orders");
      notify("Order placed successfully!");

      await Promise.all([refreshCart(), refreshOrders()]);
    } catch (caught: any) {
      notify(caught?.message || "Checkout failed");
    }
  }

  async function openRestaurant(restaurant: any) {
    setSelectedRestaurant(restaurant);
    setMenu([]);
    setMenuLoading(true);

    try {
      const result = await api(`/api/restaurants/${restaurant.id}/menu`);
      setMenu(result.dishes || []);
    } catch (caught: any) {
      notify(caught?.message || "Could not load menu");
    } finally {
      setMenuLoading(false);
    }
  }

  async function trackOrder(orderId: string) {
    try {
      const result = await api(`/api/orders/${orderId}/track`);
      setTracking(result);
    } catch (caught: any) {
      notify(caught?.message || "Could not track order");
    }
  }

  async function saveProfile(nextProfile: Profile) {
    try {
      const result = await api("/api/profile", {
        method: "PUT",
        body: nextProfile,
      });

      setProfile(result.profile);
      setCity(result.profile.city);
      setProfileComplete(true);
      localStorage.setItem("twiggy_profile_complete", "true");
      notify("Profile saved");

      await Promise.all([
        refreshDishes(query, result.profile.city),
        refreshRestaurants(result.profile.city),
      ]);

      navigate("/home");
    } catch (caught: any) {
      notify(caught?.message || "Could not update profile");
    }
  }

  function chooseCategory(name: string, searchQuery: string) {
    setCategory(name);
    setQuery(searchQuery);
    void refreshDishes(searchQuery, city);
  }

  function submitSearch(event: FormEvent) {
    event.preventDefault();
    setTab("search");
    void refreshDishes(query, city);
  }

  async function changeCity(nextCity: string) {
    try {
      const result = await api("/api/profile", {
        method: "PUT",
        body: { city: nextCity },
      });

      setProfile(result.profile);
      setCity(nextCity);

      await Promise.all([
        refreshDishes(query, nextCity),
        refreshRestaurants(nextCity),
      ]);

      notify(`Location set to ${nextCity}`);
    } catch (caught: any) {
      notify(caught?.message || "Could not change city");
    }
  }

  const handleAdd = (id: string, quantity: number) => {
    void addToCart(id, quantity);
  };

  const handleCartChange = () => {
    void refreshCart();
  };

  const handleOrder = (id: string) => {
    navigate("/orders");
    void refreshOrders();
    notify(`Order ${id} placed`);
  };

  const handleCityChange = (nextCity: string) => {
    void changeCity(nextCity);
  };

  const handleRestaurant = (restaurant: any) => {
    void openRestaurant(restaurant);
  };

  const handleTrack = (id: string) => {
    void trackOrder(id);
  };

  const handleUpdateCart = (id: number, quantity: number) => {
    void updateCartItem(id, quantity);
  };

  const handleRemoveCart = (id: number) => {
    void removeCartItem(id);
  };

  const handleCheckout = () => {
    void checkout();
  };

  if (loading) {
    return <Splash />;
  }

  if (!token) {
    return <AuthScreen onAuth={handleAuth} />;
  }

  return (
    <div className="min-h-screen bg-[#fffaf5] pb-24 lg:pb-8">
      <Header
        city={city}
        onCityChange={handleCityChange}
        query={query}
        onQueryChange={setQuery}
        onSearch={submitSearch}
        cartCount={cartCount}
        onCart={() => navigate("/cart")}
        onProfile={() => navigate("/profile")}
        onLogout={logout}
      />

      <main className="mx-auto max-w-7xl px-4 py-5 sm:px-6">
        {tab === "home" && (
          <Home
            city={city}
            category={category}
            onCategory={chooseCategory}
            restaurants={restaurants}
            dishes={dishes}
            dataLoading={dataLoading}
            onRestaurant={handleRestaurant}
            onAdd={handleAdd}
            onSeeAll={() => navigate("/search")}
            onChat={() => navigate("/chat")}
          />
        )}

        {tab === "search" && (
          <Search
            query={query}
            setQuery={setQuery}
            onSubmit={submitSearch}
            dishes={dishes}
            onAdd={handleAdd}
            loading={dataLoading}
          />
        )}

        {tab === "orders" && (
          <OrdersPanel orders={orders} onTrack={handleTrack} />
        )}

        {tab === "profile" && profile && (
          <ProfilePanel profile={profile} onSave={saveProfile} />
        )}
      </main>

      <BottomNav
        tab={tab}
        setTab={setTab}
        cartCount={cartCount}
        onCart={() => navigate("/cart")}
      />

      {cartOpen && (
        <CartDrawer
          cart={cart}
          onClose={() => navigate("/home")}
          onUpdate={handleUpdateCart}
          onRemove={handleRemoveCart}
          onCheckout={handleCheckout}
        />
      )}

      {selectedRestaurant && (
        <RestaurantModal
          restaurant={selectedRestaurant}
          menu={menu}
          loading={menuLoading}
          onClose={() => setSelectedRestaurant(null)}
          onAdd={handleAdd}
        />
      )}

      {tracking && (
        <TrackingModal
          tracking={tracking}
          onClose={() => setTracking(null)}
        />
      )}

      {chatOpen && (
        <ChatPanel
          onClose={() => navigate("/home")}
          onCartChange={handleCartChange}
          onOrder={handleOrder}
          onAdd={handleAdd}
          profile={profile}
        />
      )}

      {!chatOpen && (
        <button
          type="button"
          onClick={() => navigate("/chat")}
          className="fixed bottom-24 right-4 z-40 inline-flex items-center gap-2 rounded-full bg-orange-600 px-4 py-3 font-bold text-white shadow-xl lg:bottom-6"
        >
          <Icon name="chat" size={20} />
          Genie
        </button>
      )}

      {toast && (
        <div className="fixed bottom-28 left-1/2 z-[60] -translate-x-1/2 rounded-full bg-stone-900 px-4 py-2 text-sm font-semibold text-white shadow-xl">
          {toast}
        </div>
      )}

      {user && (
        <span className="hidden">
          Signed in as {user.email || user.display_name || "guest"}
        </span>
      )}
    </div>
  );
}
