import { useEffect, useState } from 'react'
import {
  Bike,
  CheckCircle2,
  ChefHat,
  ChevronDown,
  ChevronUp,
  Clock,
  MapPin,
  PackageCheck,
  Receipt,
  XCircle,
} from 'lucide-react'
import type { Order, OrderStatus } from '../types/twiggy'

interface OrderTrackerProps {
  order: Order | null
  orders: Order[]
  deliveryAddress?: string
  busy: boolean
  onSelectOrder: (orderId: string) => void
  onCancelOrder: (orderId: string) => Promise<void>
}

const STEPS: Array<{ key: OrderStatus; label: string; icon: typeof Receipt }> = [
  { key: 'PLACED', label: 'Placed', icon: Receipt },
  { key: 'ACCEPTED', label: 'Accepted', icon: CheckCircle2 },
  { key: 'PREPARING', label: 'Preparing', icon: ChefHat },
  { key: 'OUT_FOR_DELIVERY', label: 'On the way', icon: Bike },
  { key: 'DELIVERED', label: 'Delivered', icon: PackageCheck },
]

function shortOrderTag(id: string): string {
  return `#${id.replace(/^ord_/, '').slice(-4)}`
}

function formatOrderTime(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  const timeStr = date.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
  const now = new Date()
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  const orderDay = new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime()
  const diffDays = Math.round((today - orderDay) / 86400000)

  if (diffDays <= 0) return timeStr
  if (diffDays === 1) return `Yesterday · ${timeStr}`
  return `${date.toLocaleDateString([], { month: 'short', day: 'numeric' })} · ${timeStr}`
}

export function OrderTracker({
  order,
  orders,
  deliveryAddress,
  busy,
  onSelectOrder,
  onCancelOrder,
}: OrderTrackerProps) {
  const isTerminal = order?.status === 'DELIVERED' || order?.status === 'CANCELLED'
  const [expanded, setExpanded] = useState(!isTerminal)

  // Auto-expand when switching to an active order; auto-collapse when terminal
  useEffect(() => {
    setExpanded(!isTerminal)
  }, [order?.id, isTerminal])

  if (!order) {
    return (
      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="mb-2 flex items-center gap-2">
          <Bike className="h-4 w-4 text-slate-400" />
          <h2 className="text-sm font-semibold text-slate-900">Order Tracker</h2>
        </div>
        <p className="text-xs text-slate-500">
          No active order yet. Place an order to watch live status updates stream into both this panel and the chat.
        </p>
      </section>
    )
  }

  const isCancelled = order.status === 'CANCELLED'
  const isDelivered = order.status === 'DELIVERED'
  const currentIdx = STEPS.findIndex((s) => s.key === order.status)
  const canCancel = order.status === 'PLACED' || order.status === 'ACCEPTED'
  const activeOrders = orders.filter((o) => o.status !== 'DELIVERED' && o.status !== 'CANCELLED')
  const pastOrders = orders.filter((o) => o.status === 'DELIVERED' || o.status === 'CANCELLED')

  const statusPillCls = isCancelled
    ? 'bg-red-100 text-red-700'
    : isDelivered
      ? 'bg-emerald-100 text-emerald-700'
      : 'bg-brand-100 text-brand-700'

  const compactLabel = isDelivered
    ? `Order Delivered · ₹${order.total_inr}`
    : isCancelled
      ? `Order Cancelled · ₹${order.total_inr}`
      : `${order.status.replace(/_/g, ' ')} · ₹${order.total_inr}`

  return (
    <section className="rounded-xl border border-slate-200 bg-white shadow-sm">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center justify-between gap-2 px-4 py-3 text-left transition hover:bg-slate-50/70"
      >
        <div className="min-w-0">
          {expanded ? (
            <>
              <h2 className="text-sm font-semibold text-slate-900">Order Tracker</h2>
              <p className="font-mono text-[10px] text-slate-500" title={order.id}>
                {order.id.length > 14 ? `${order.id.slice(0, 12)}…` : order.id} · {formatOrderTime(order.created_at)}
              </p>
            </>
          ) : (
            <div className="flex items-center gap-2">
              {isDelivered ? (
                <PackageCheck className="h-4 w-4 shrink-0 text-emerald-600" />
              ) : isCancelled ? (
                <XCircle className="h-4 w-4 shrink-0 text-red-600" />
              ) : (
                <Bike className="h-4 w-4 shrink-0 text-brand-600" />
              )}
              <div className="min-w-0">
                <p className="truncate text-xs font-semibold text-slate-900">{compactLabel}</p>
                <p className="truncate text-[10px] text-slate-500">
                  {order.restaurant_name} · {shortOrderTag(order.id)} · {formatOrderTime(order.created_at)}
                </p>
              </div>
            </div>
          )}
        </div>

        <div className="flex shrink-0 items-center gap-1.5">
          {expanded && (
            <span
              className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide ${statusPillCls}`}
            >
              {order.status.replace(/_/g, ' ')}
            </span>
          )}
          {expanded ? (
            <ChevronUp className="h-4 w-4 text-slate-400" />
          ) : (
            <ChevronDown className="h-4 w-4 text-slate-400" />
          )}
        </div>
      </button>

      {expanded && (
        <div className="border-t border-slate-100">
          {(activeOrders.length > 1 || pastOrders.length > 0) && (
            <div className="space-y-2 border-b border-slate-100 px-4 py-2.5">
              {activeOrders.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {activeOrders.map((o) => (
                    <button
                      key={o.id}
                      type="button"
                      onClick={() => onSelectOrder(o.id)}
                      className={`shrink-0 rounded-md border px-2 py-0.5 text-[10px] font-medium transition ${
                        o.id === order.id
                          ? 'border-brand-300 bg-brand-50 text-brand-700'
                          : 'border-slate-200 bg-slate-50 text-slate-600 hover:bg-slate-100'
                      }`}
                    >
                      {shortOrderTag(o.id)} · ₹{o.total_inr}
                    </button>
                  ))}
                </div>
              )}

              {pastOrders.length > 0 && (
                <select
                  aria-label="Past orders"
                  value={pastOrders.some((o) => o.id === order.id) ? order.id : ''}
                  onChange={(e) => {
                    if (e.target.value) onSelectOrder(e.target.value)
                  }}
                  className="w-full rounded-md border border-slate-200 bg-slate-50 px-2 py-1 text-[11px] text-slate-600 focus:border-brand-400 focus:outline-none"
                >
                  <option value="">Past orders ({pastOrders.length})…</option>
                  {pastOrders.map((o) => (
                    <option key={o.id} value={o.id}>
                      {formatOrderTime(o.created_at)} · {shortOrderTag(o.id)} · {o.restaurant_name} · ₹{o.total_inr} ({o.status})
                    </option>
                  ))}
                </select>
              )}
            </div>
          )}

          <div className="space-y-4 p-4">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-slate-800">{order.restaurant_name}</span>
              <span className="inline-flex items-center gap-1 text-[11px] text-slate-500">
                <Clock className="h-3 w-3" />
                ETA {order.eta_mins}m · ₹{order.total_inr}
              </span>
            </div>

            {isCancelled ? (
              <div className="flex items-center gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800">
                <XCircle className="h-5 w-5 shrink-0 text-red-600" />
                <div>
                  <p className="font-semibold">Order cancelled</p>
                  <p className="text-[11px] text-red-700">No charges were captured.</p>
                </div>
              </div>
            ) : (
              <ol className="space-y-2.5">
                {STEPS.map((step, idx) => {
                  const Icon = step.icon
                  const done = idx < currentIdx || isDelivered
                  const active = idx === currentIdx && !isDelivered
                  return (
                    <li key={step.key} className="flex items-center gap-3">
                      <div
                        className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full border transition ${
                          done
                            ? 'border-emerald-500 bg-emerald-500 text-white'
                            : active
                              ? 'border-brand-500 bg-brand-50 text-brand-600 ring-2 ring-brand-200'
                              : 'border-slate-200 bg-slate-50 text-slate-400'
                        }`}
                      >
                        <Icon className="h-3.5 w-3.5" />
                      </div>
                      <div className="flex flex-1 items-center justify-between">
                        <span
                          className={`text-xs font-medium ${
                            done || active ? 'text-slate-900' : 'text-slate-400'
                          }`}
                        >
                          {step.label}
                        </span>
                        {active && <span className="h-2 w-2 animate-pulse rounded-full bg-brand-500" />}
                      </div>
                    </li>
                  )
                })}
              </ol>
            )}

            <div className="rounded-lg bg-slate-50 p-2.5 text-[11px] text-slate-600">
              {order.items_snapshot.map((it) => (
                <div key={it.dish_id} className="flex justify-between py-0.5">
                  <span className="truncate">
                    {it.quantity} × {it.dish_name}
                  </span>
                  <span className="ml-2 shrink-0 tabular-nums">₹{it.line_total}</span>
                </div>
              ))}
            </div>

            {deliveryAddress && (
              <div className="flex items-start gap-1.5 text-[11px] text-slate-500">
                <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0 text-brand-500" />
                <span className="truncate" title={deliveryAddress}>
                  {deliveryAddress}
                </span>
              </div>
            )}

            {canCancel && (
              <button
                type="button"
                disabled={busy}
                onClick={() => onCancelOrder(order.id)}
                className="w-full rounded-lg border border-red-200 bg-white px-3 py-1.5 text-xs font-semibold text-red-600 transition hover:bg-red-50 disabled:opacity-50"
              >
                Cancel Order
              </button>
            )}
          </div>
        </div>
      )}
    </section>
  )
}
