import { useState } from 'react'
import {
  AlertTriangle,
  Check,
  Leaf,
  LogIn,
  LogOut,
  MapPin,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  UserCircle2,
  Wallet,
} from 'lucide-react'
import type { DietType, UserProfile } from '../types/twiggy'

interface ProfileBarProps {
  user: UserProfile | null
  switching: boolean
  onLogoClick?: () => void
  onOpenAuth: () => void
  onLogout: () => void
  onSwitchEvalProfile: (params: {
    diet: DietType
    allergens: string[]
    city: string
    budget: number
  }) => Promise<void>
  onUpdateProfile: (params: { line1: string; name?: string }) => Promise<void>
}

const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune']
const ALLERGENS = ['peanut', 'dairy', 'egg', 'gluten', 'shellfish', 'soy', 'tree_nut']

const DIET_STYLE: Record<DietType, { label: string; cls: string }> = {
  jain: { label: 'Jain', cls: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
  veg: { label: 'Veg', cls: 'bg-green-50 text-green-700 border-green-200' },
  eggetarian: { label: 'Eggetarian', cls: 'bg-amber-50 text-amber-700 border-amber-200' },
  nonveg: { label: 'Non-Veg', cls: 'bg-rose-50 text-rose-700 border-rose-200' },
}

const PRESETS: Array<{
  label: string
  diet: DietType
  allergens: string[]
  city: string
  budget: number
}> = [
  { label: 'Veg · No Peanut · BLR', diet: 'veg', allergens: ['peanut'], city: 'Bengaluru', budget: 500 },
  { label: 'Jain · Mumbai', diet: 'jain', allergens: [], city: 'Mumbai', budget: 450 },
  { label: 'Non-Veg · No Shellfish · MAA', diet: 'nonveg', allergens: ['shellfish'], city: 'Chennai', budget: 600 },
  { label: 'Veg · No Dairy · DEL', diet: 'veg', allergens: ['dairy'], city: 'Delhi', budget: 400 },
]

export function ProfileBar({
  user,
  switching,
  onLogoClick,
  onOpenAuth,
  onLogout,
  onSwitchEvalProfile,
  onUpdateProfile,
}: ProfileBarProps) {
  const [open, setOpen] = useState(false)
  const [diet, setDiet] = useState<DietType>(user?.diet ?? 'veg')
  const [allergens, setAllergens] = useState<string[]>(user?.allergens ?? ['peanut'])
  const [city, setCity] = useState(user?.city ?? 'Bengaluru')
  const [budget, setBudget] = useState(user?.default_budget ?? 500)
  const [fullName, setFullName] = useState(user?.address?.name ?? '')
  const [addressLine, setAddressLine] = useState(user?.address?.line1 ?? '')
  const [detailsSaved, setDetailsSaved] = useState(false)

  const displayName =
    user?.address?.name?.trim() ||
    (user && !user.is_eval_user && user.email
      ? user.email.split('@')[0].replace(/[._-]+/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
      : '')
  const firstName = displayName ? displayName.split(/\s+/)[0] : ''

  const toggleAllergen = (a: string) => {
    setAllergens((prev) => (prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]))
  }

  const handleApplyEval = async () => {
    await onSwitchEvalProfile({ diet, allergens, city, budget })
    setOpen(false)
  }

  const dietMeta = user ? DIET_STYLE[user.diet] : null

  return (
    <header className="relative z-20 flex h-16 shrink-0 items-center justify-between border-b border-slate-200 bg-white/95 px-4 shadow-sm backdrop-blur sm:px-6">
      <button
        type="button"
        onClick={onLogoClick}
        className="flex items-center gap-3 rounded-xl text-left transition hover:opacity-85"
        title="Back to home"
      >
        <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-brand-500 to-brand-600 text-white shadow-sm ring-1 ring-brand-600/20">
          <Sparkles className="h-5 w-5" />
        </div>
        <div className="leading-tight">
          <h1 className="text-base font-bold tracking-tight text-slate-900">Twiggy Genie</h1>
          <p className="hidden text-xs text-slate-500 sm:block">
            Your smart food ordering assistant
          </p>
        </div>
      </button>

      {user && (
        <div className="flex flex-wrap items-center justify-end gap-1.5 sm:gap-2">
          {dietMeta && (
            <span
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-semibold ${dietMeta.cls}`}
              title="Active dietary constraint (enforced in Python)"
            >
              <Leaf className="h-3.5 w-3.5" />
              {dietMeta.label}
            </span>
          )}

          {user.allergens.length > 0 ? (
            <div className="hidden items-center gap-1 md:flex">
              {user.allergens.map((a) => (
                <span
                  key={a}
                  className="inline-flex items-center gap-1 rounded-full border border-red-200 bg-red-50 px-2 py-1 text-xs font-medium text-red-700"
                >
                  <AlertTriangle className="h-3 w-3" />
                  no {a}
                </span>
              ))}
            </div>
          ) : (
            <span className="hidden items-center gap-1 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs text-slate-500 md:inline-flex">
              <ShieldCheck className="h-3 w-3 text-emerald-600" />
              No allergens
            </span>
          )}

          <span className="hidden items-center gap-1 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 sm:inline-flex">
            <MapPin className="h-3.5 w-3.5 text-brand-500" />
            {user.city}
          </span>

          <span className="hidden items-center gap-1 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 sm:inline-flex">
            <Wallet className="h-3.5 w-3.5 text-slate-500" />
            ₹{user.default_budget}
          </span>

          {user.is_eval_user && (
            <button
              type="button"
              onClick={() => {
                setOpen(false)
                onOpenAuth()
              }}
              className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-slate-800"
            >
              <LogIn className="h-3.5 w-3.5" />
              Sign In
            </button>
          )}

          <button
            type="button"
            onClick={() => {
              setDiet(user.diet)
              setAllergens(user.allergens)
              setCity(user.city)
              setBudget(user.default_budget)
              setFullName(user.address?.name ?? '')
              setAddressLine(user.address?.line1 ?? '')
              setDetailsSaved(false)
              setOpen((v) => !v)
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:border-slate-400 hover:bg-slate-50"
          >
            <UserCircle2 className="h-4 w-4 text-brand-500" />
            <span className="hidden max-w-[110px] truncate sm:inline">{firstName || 'Profile'}</span>
          </button>
        </div>
      )}

      {open && user && (
        <div className="absolute right-4 top-14 w-80 rounded-2xl border border-slate-200 bg-white p-4 shadow-2xl sm:right-6">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-bold text-slate-900">Preferences &amp; Address</h2>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="text-xs text-slate-400 hover:text-slate-600"
            >
              Close
            </button>
          </div>

          <div className="mb-3 space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs">
            <label className="block">
              <span className="mb-1 block font-medium text-slate-600">Your Name</span>
              <input
                type="text"
                value={fullName}
                onChange={(e) => {
                  setFullName(e.target.value)
                  setDetailsSaved(false)
                }}
                placeholder="e.g. Harshita Sharma"
                className="w-full rounded-md border border-slate-300 bg-white px-2 py-1 text-[11px] focus:border-brand-500 focus:outline-none"
              />
            </label>
            <label className="block">
              <span className="mb-1 flex items-center gap-1 font-medium text-slate-600">
                <MapPin className="h-3 w-3 text-brand-500" />
                Delivery Address
              </span>
              <input
                type="text"
                value={addressLine}
                onChange={(e) => {
                  setAddressLine(e.target.value)
                  setDetailsSaved(false)
                }}
                placeholder="House/Flat, street, landmark…"
                className="w-full rounded-md border border-slate-300 bg-white px-2 py-1 text-[11px] focus:border-brand-500 focus:outline-none"
              />
            </label>
            <div className="flex items-center justify-between gap-2 pt-0.5">
              <p className="truncate text-[10px] text-slate-400">
                {user.email}
                {user.is_eval_user ? ' (guest eval)' : ''}
              </p>
              <button
                type="button"
                disabled={switching || !addressLine.trim()}
                onClick={async () => {
                  await onUpdateProfile({
                    line1: addressLine.trim(),
                    name: fullName.trim() || undefined,
                  })
                  setDetailsSaved(true)
                }}
                className="shrink-0 rounded-md bg-slate-900 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-slate-800 disabled:opacity-40"
              >
                {detailsSaved ? 'Saved ✓' : 'Save'}
              </button>
            </div>
          </div>

          <div className="mb-2 text-[10px] font-bold uppercase tracking-wider text-slate-400">
            Test Profile Switcher
          </div>
          <div className="mb-3 flex flex-wrap gap-1.5">
            {PRESETS.map((p) => (
              <button
                key={p.label}
                type="button"
                disabled={switching}
                onClick={async () => {
                  await onSwitchEvalProfile(p)
                  setOpen(false)
                }}
                className="rounded-md border border-slate-200 bg-slate-50 px-2 py-1 text-[11px] font-medium text-slate-700 transition hover:border-brand-400 hover:bg-brand-50 hover:text-brand-700"
              >
                {p.label}
              </button>
            ))}
          </div>

          <div className="space-y-3 border-t border-slate-100 pt-3 text-xs">
            <div className="grid grid-cols-2 gap-2">
              <label className="block">
                <span className="mb-1 block font-medium text-slate-600">Diet</span>
                <select
                  value={diet}
                  onChange={(e) => setDiet(e.target.value as DietType)}
                  className="w-full rounded-lg border border-slate-300 px-2 py-1.5 text-xs focus:border-brand-500 focus:outline-none"
                >
                  <option value="veg">Veg</option>
                  <option value="jain">Jain</option>
                  <option value="eggetarian">Eggetarian</option>
                  <option value="nonveg">Non-Veg</option>
                </select>
              </label>

              <label className="block">
                <span className="mb-1 block font-medium text-slate-600">City</span>
                <select
                  value={city}
                  onChange={(e) => setCity(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-2 py-1.5 text-xs focus:border-brand-500 focus:outline-none"
                >
                  {CITIES.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            <label className="block">
              <span className="mb-1 block font-medium text-slate-600">Budget (₹)</span>
              <input
                type="number"
                min={0}
                step={50}
                value={budget}
                onChange={(e) => setBudget(Number(e.target.value) || 0)}
                className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs focus:border-brand-500 focus:outline-none"
              />
            </label>

            <div>
              <span className="mb-1.5 block font-medium text-slate-600">Allergens</span>
              <div className="flex flex-wrap gap-1.5">
                {ALLERGENS.map((a) => {
                  const active = allergens.includes(a)
                  return (
                    <button
                      key={a}
                      type="button"
                      onClick={() => toggleAllergen(a)}
                      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium transition ${
                        active
                          ? 'border-red-300 bg-red-50 text-red-700'
                          : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
                      }`}
                    >
                      {active && <Check className="h-3 w-3" />}
                      {a}
                    </button>
                  )
                })}
              </div>
            </div>

            <div className="flex items-center gap-2 pt-1">
              <button
                type="button"
                disabled={switching}
                onClick={handleApplyEval}
                className="flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-brand-600 px-3 py-2 text-xs font-semibold text-white transition hover:bg-brand-700 disabled:opacity-60"
              >
                {switching && <RefreshCw className="h-3.5 w-3.5 animate-spin" />}
                Switch Eval Profile
              </button>
              <button
                type="button"
                onClick={() => {
                  setOpen(false)
                  onLogout()
                }}
                className="inline-flex items-center gap-1 rounded-lg border border-red-200 bg-red-50 px-2.5 py-2 text-xs font-semibold text-red-700 hover:bg-red-100"
              >
                <LogOut className="h-3.5 w-3.5" />
                Log out
              </button>
            </div>
          </div>
        </div>
      )}
    </header>
  )
}
