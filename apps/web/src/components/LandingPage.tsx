import {
  ArrowRight,
  Bike,
  CheckCircle2,
  MapPin,
  ShieldCheck,
  Sparkles,
  UtensilsCrossed,
} from 'lucide-react'

interface LandingPageProps {
  onOrderNow: () => void
  busy?: boolean
}

const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune']

const HIGHLIGHTS = [
  {
    icon: ShieldCheck,
    title: 'Safe by Code',
    desc: 'Diet rules (Veg, Jain, Eggetarian, Non-Veg) and allergen checks are verified automatically before anything hits your cart.',
    tone: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  },
  {
    icon: CheckCircle2,
    title: 'Always Confirms First',
    desc: 'Genie shows a locked price preview, ETA, and extra warning above ₹2,000 — never places an order without your explicit yes.',
    tone: 'bg-brand-50 text-brand-700 border-brand-200',
  },
  {
    icon: Bike,
    title: 'Live Order Tracking',
    desc: 'Watch every step stream live from Placed to Delivered right beside your cart and inside the conversation.',
    tone: 'bg-slate-100 text-slate-700 border-slate-200',
  },
]

export function LandingPage({ onOrderNow, busy = false }: LandingPageProps) {
  return (
    <div className="flex min-h-full flex-col bg-white text-slate-900">
      {/* Top Navbar matching app brand logo & colors */}
      <header className="sticky top-0 z-20 border-b border-slate-200/80 bg-white/95 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-brand-500 to-brand-600 text-white shadow-sm ring-1 ring-brand-600/20">
              <Sparkles className="h-5 w-5" />
            </div>
            <div className="leading-tight">
              <span className="text-lg font-extrabold tracking-tight text-slate-900">
                Twiggy <span className="text-brand-600">Genie</span>
              </span>
              <p className="hidden text-[11px] font-medium text-slate-500 sm:block">
                Your smart food ordering assistant
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <span className="hidden items-center gap-1.5 rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-600 md:inline-flex">
              <MapPin className="h-3.5 w-3.5 text-brand-500" />
              6 Cities · 120 Restaurants
            </span>
            <button
              type="button"
              onClick={onOrderNow}
              disabled={busy}
              className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-brand-500 to-brand-600 px-4 py-2 text-xs font-bold text-white shadow-sm transition hover:from-brand-600 hover:to-brand-700 disabled:opacity-60"
            >
              Order Now
              <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </header>

      {/* Full-bleed Hero with Indian Food Background */}
      <section className="relative flex min-h-[540px] flex-1 items-center overflow-hidden bg-slate-900">
        <img
          src="/hero-food.jpg"
          alt="Fresh Indian dishes including biryani, dosa, paneer tikka masala, and desserts"
          className="absolute inset-0 h-full w-full object-cover object-center"
        />
        {/* Warm editorial gradient overlay for crisp text readability */}
        <div className="absolute inset-0 bg-gradient-to-r from-slate-950/90 via-slate-950/70 to-brand-950/35" />
        <div className="absolute inset-0 bg-gradient-to-t from-slate-950/60 via-transparent to-transparent" />

        <div className="relative z-10 mx-auto w-full max-w-6xl px-4 py-16 sm:px-6 sm:py-20">
          <div className="max-w-xl">
            <div className="mb-5 inline-flex items-center gap-2 rounded-full border border-brand-400/40 bg-brand-500/20 px-3.5 py-1 text-xs font-semibold text-brand-100 backdrop-blur-sm">
              <UtensilsCrossed className="h-3.5 w-3.5 text-brand-300" />
              3,000+ dishes · Zero allergen surprises
            </div>

            <h1 className="text-4xl font-extrabold leading-[1.08] tracking-tight text-white sm:text-5xl lg:text-6xl">
              Crave it. Say it.{' '}
              <span className="bg-gradient-to-r from-brand-300 to-amber-300 bg-clip-text text-transparent">
                Ordered safely.
              </span>
            </h1>

            <p className="mt-5 text-base leading-relaxed text-slate-200 sm:text-lg">
              Meet <strong className="font-semibold text-white">Twiggy Genie</strong> — tell it what
              you&apos;re in the mood for, your spice level, diet, and budget. It finds the best
              nearby spots and keeps every bite safe.
            </p>

            <div className="mt-8 flex flex-wrap items-center gap-3">
              <button
                type="button"
                onClick={onOrderNow}
                disabled={busy}
                className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-brand-500 to-brand-600 px-6 py-3.5 text-sm font-bold text-white shadow-lg shadow-brand-600/30 transition hover:scale-[1.02] hover:from-brand-600 hover:to-brand-700 disabled:opacity-60"
              >
                <Sparkles className="h-4 w-4" />
                Order Now
                <ArrowRight className="h-4 w-4" />
              </button>
            </div>

            {/* Compact sample prompt hint */}
            <div className="mt-7 inline-flex items-center gap-2 rounded-xl border border-white/15 bg-slate-900/60 px-3.5 py-2 text-xs text-slate-200 backdrop-blur-sm">
              <span className="font-semibold text-brand-300">Try saying:</span>
              <span className="italic">
                &ldquo;Spicy veg dinner under ₹300 in 30 mins, no peanuts&rdquo;
              </span>
            </div>
          </div>
        </div>
      </section>

      {/* Clean Feature Strip */}
      <section className="border-t border-slate-200 bg-slate-50 py-10">
        <div className="mx-auto max-w-6xl px-4 sm:px-6">
          <div className="grid gap-4 md:grid-cols-3">
            {HIGHLIGHTS.map(({ icon: Icon, title, desc, tone }) => (
              <div
                key={title}
                className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm transition hover:shadow-md"
              >
                <div
                  className={`mb-3 inline-flex h-10 w-10 items-center justify-center rounded-xl border ${tone}`}
                >
                  <Icon className="h-5 w-5" />
                </div>
                <h2 className="text-sm font-bold text-slate-900">{title}</h2>
                <p className="mt-1.5 text-xs leading-relaxed text-slate-600">{desc}</p>
              </div>
            ))}
          </div>

          {/* Footer city strip */}
          <div className="mt-8 flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-5 text-xs text-slate-500">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-semibold text-slate-700">Delivering across:</span>
              {CITIES.map((city) => (
                <span
                  key={city}
                  className="rounded-full border border-slate-200 bg-white px-2.5 py-0.5 text-[11px] font-medium text-slate-600"
                >
                  {city}
                </span>
              ))}
            </div>
            <span className="text-[11px] text-slate-400">
              © {new Date().getFullYear()} Twiggy Genie
            </span>
          </div>
        </div>
      </section>
    </div>
  )
}
