import { useEffect, useState } from 'react'
import {
  AlertTriangle,
  Clock,
  MapPin,
  Minus,
  Plus,
  ShieldCheck,
  ShoppingBag,
  Trash2,
} from 'lucide-react'
import type { Cart, OrderPreview } from '../types/twiggy'

interface CartPanelProps {
  cart: Cart | null
  preview: OrderPreview | null
  deliveryAddress?: string
  busy: boolean
  error: string | null
  onUpdateQty: (dishId: string, qty: number) => Promise<void>
  onClearCart: () => Promise<void>
  onPreview: () => Promise<void>
  onPlaceOrder: (confirmationId: string, confirmHighValue: boolean) => Promise<void>
  onCancelPreview: () => void
}

export function CartPanel({
  cart,
  preview,
  deliveryAddress,
  busy,
  error,
  onUpdateQty,
  onClearCart,
  onPreview,
  onPlaceOrder,
  onCancelPreview,
}: CartPanelProps) {
  const [ackHighValue, setAckHighValue] = useState(false)
  const [secondsLeft, setSecondsLeft] = useState<number | null>(null)

  useEffect(() => {
    setAckHighValue(false)
    if (!preview) {
      setSecondsLeft(null)
      return
    }
    const update = () => {
      const diff = Math.max(0, Math.floor((new Date(preview.expires_at).getTime() - Date.now()) / 1000))
      setSecondsLeft(diff)
    }
    update()
    const id = window.setInterval(update, 1000)
    return () => window.clearInterval(id)
  }, [preview])

  const items = cart?.items ?? []
  const totalInr = cart?.total_inr ?? 0
  const isHighValue = Boolean(cart?.requires_high_value_ack || totalInr > 2000)

  return (
    <section className="rounded-xl border border-slate-200 bg-white shadow-sm">
      <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
        <div className="flex items-center gap-2">
          <ShoppingBag className="h-4 w-4 text-brand-600" />
          <h2 className="text-sm font-semibold text-slate-900">Live Cart</h2>
          {cart && cart.item_count > 0 && (
            <span className="rounded-full bg-brand-100 px-2 py-0.5 text-[11px] font-bold text-brand-700">
              {cart.item_count}
            </span>
          )}
        </div>
        {items.length > 0 && (
          <button
            type="button"
            disabled={busy}
            onClick={onClearCart}
            className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium text-slate-500 transition hover:bg-red-50 hover:text-red-600"
            title="Clear cart so you can switch restaurants"
          >
            <Trash2 className="h-3.5 w-3.5" />
            Clear &amp; Switch
          </button>
        )}
      </div>

      <div className="space-y-3 p-4">
        {isHighValue && (
          <div className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 p-2.5 text-xs text-amber-900">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
            <div>
              <p className="font-semibold">High-value order (&gt; ₹2,000)</p>
              <p className="text-[11px] text-amber-800">
                Explicit confirmation is required before placing this order.
              </p>
            </div>
          </div>
        )}

        {error && (
          <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
            {error}
          </div>
        )}

        {items.length === 0 ? (
          <div className="py-6 text-center">
            <ShoppingBag className="mx-auto mb-2 h-8 w-8 text-slate-300" />
            <p className="text-xs font-medium text-slate-500">Your cart is empty</p>
            <p className="mt-1 text-[11px] text-slate-400">
              Ask Genie to find dishes matching your diet &amp; budget.
            </p>
          </div>
        ) : (
          <>
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-slate-800">{cart?.restaurant_name}</span>
              {cart?.eta_mins != null && (
                <span className="inline-flex items-center gap-1 text-[11px] text-slate-500">
                  <Clock className="h-3 w-3" />
                  ~{cart.eta_mins} mins
                </span>
              )}
            </div>

            <ul className="divide-y divide-slate-100 rounded-lg border border-slate-100">
              {items.map((item) => (
                <li key={item.dish_id} className="flex items-center justify-between gap-2 px-3 py-2.5">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5">
                      <span
                        className={`inline-block h-2 w-2 shrink-0 rounded-full ${
                          item.veg_type === 'veg'
                            ? 'bg-emerald-500'
                            : item.veg_type === 'egg'
                              ? 'bg-amber-500'
                              : 'bg-rose-500'
                        }`}
                      />
                      <span className="truncate text-xs font-medium text-slate-900">
                        {item.dish_name}
                      </span>
                    </div>
                    <div className="mt-0.5 text-[11px] text-slate-500">
                      ₹{item.unit_price} each · {item.jain_friendly ? 'Jain' : item.veg_type}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => onUpdateQty(item.dish_id, item.quantity - 1)}
                      className="flex h-6 w-6 items-center justify-center rounded border border-slate-200 text-slate-600 hover:bg-slate-50"
                    >
                      <Minus className="h-3 w-3" />
                    </button>
                    <span className="w-5 text-center text-xs font-semibold tabular-nums">
                      {item.quantity}
                    </span>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => onUpdateQty(item.dish_id, item.quantity + 1)}
                      className="flex h-6 w-6 items-center justify-center rounded border border-slate-200 text-slate-600 hover:bg-slate-50"
                    >
                      <Plus className="h-3 w-3" />
                    </button>
                    <span className="ml-1 w-12 text-right text-xs font-semibold tabular-nums text-slate-900">
                      ₹{item.line_total}
                    </span>
                  </div>
                </li>
              ))}
            </ul>

            {deliveryAddress && (
              <div className="flex items-start gap-1.5 rounded-lg bg-slate-50 px-2.5 py-1.5 text-[11px] text-slate-600">
                <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0 text-brand-500" />
                <span className="truncate" title={deliveryAddress}>
                  Delivering to: <span className="font-medium text-slate-800">{deliveryAddress}</span>
                </span>
              </div>
            )}

            <div className="flex items-center justify-between border-t border-slate-100 pt-2 text-sm font-bold text-slate-900">
              <span>Total</span>
              <span className="tabular-nums">₹{totalInr}</span>
            </div>

            {cart?.warnings &&
              cart.warnings
                .filter((w) => !w.toLowerCase().includes('high-value'))
                .map((w, i) => (
                  <p key={i} className="rounded bg-slate-50 px-2.5 py-1.5 text-[11px] text-slate-600">
                    {w}
                  </p>
                ))}

            {!preview ? (
              <button
                type="button"
                disabled={busy || cart?.restaurant_is_open === false}
                onClick={onPreview}
                className="flex w-full items-center justify-center gap-1.5 rounded-lg bg-brand-600 px-3 py-2 text-xs font-semibold text-white transition hover:bg-brand-700 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <ShieldCheck className="h-4 w-4" />
                Preview Order &amp; Lock Price
              </button>
            ) : (
              <div className="space-y-2.5 rounded-lg border border-brand-200 bg-brand-50/60 p-3">
                <div className="flex items-center justify-between text-[11px]">
                  <span className="font-semibold text-brand-800">Confirmation Ready</span>
                  <span className="font-mono text-brand-700">
                    {secondsLeft != null ? `${Math.floor(secondsLeft / 60)}:${String(secondsLeft % 60).padStart(2, '0')} left` : ''}
                  </span>
                </div>
                <div className="truncate font-mono text-[10px] text-slate-600" title={preview.confirmation_id}>
                  ID: {preview.confirmation_id}
                </div>

                {preview.requires_high_value_ack && (
                  <label className="flex items-start gap-2 rounded bg-amber-100/80 p-2 text-[11px] text-amber-900">
                    <input
                      type="checkbox"
                      checked={ackHighValue}
                      onChange={(e) => setAckHighValue(e.target.checked)}
                      className="mt-0.5 rounded border-amber-400 text-amber-600"
                    />
                    <span>I confirm this order exceeds ₹2,000 (₹{preview.total_inr}).</span>
                  </label>
                )}

                <div className="flex gap-2">
                  <button
                    type="button"
                    disabled={
                      busy ||
                      secondsLeft === 0 ||
                      (preview.requires_high_value_ack && !ackHighValue)
                    }
                    onClick={() => onPlaceOrder(preview.confirmation_id, ackHighValue)}
                    className="flex-1 rounded-lg bg-emerald-600 px-3 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                  >
                    Confirm &amp; Place
                  </button>
                  <button
                    type="button"
                    onClick={onCancelPreview}
                    className="rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-xs font-medium text-slate-600 hover:bg-slate-50"
                  >
                    Back
                  </button>
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </section>
  )
}
