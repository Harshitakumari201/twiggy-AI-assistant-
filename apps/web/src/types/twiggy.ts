export type DietType = 'veg' | 'jain' | 'eggetarian' | 'nonveg'

export type VegType = 'veg' | 'egg' | 'nonveg'

export type OrderStatus =
  | 'PLACED'
  | 'ACCEPTED'
  | 'PREPARING'
  | 'OUT_FOR_DELIVERY'
  | 'DELIVERED'
  | 'CANCELLED'

export interface Address {
  lat: number
  lng: number
  line1: string
  name?: string | null
}

export interface UserProfile {
  id: string
  email: string
  diet: DietType
  allergens: string[]
  city: string
  default_budget: number
  address: Address
  is_eval_user: boolean
}

export interface CartItem {
  dish_id: string
  dish_name: string
  veg_type: VegType
  jain_friendly: boolean
  spice_level: number
  allergens: string[]
  unit_price: number
  quantity: number
  line_total: number
  prep_minutes: number
}

export interface Cart {
  user_id: string
  restaurant_id: string | null
  restaurant_name: string | null
  restaurant_is_open: boolean | null
  items: CartItem[]
  item_count: number
  total_inr: number
  eta_mins: number | null
  requires_high_value_ack: boolean
  warnings: string[]
}

export interface OrderPreview {
  confirmation_id: string
  expires_at: string
  restaurant_id: string
  restaurant_name: string
  items: CartItem[]
  total_inr: number
  eta_mins: number
  requires_high_value_ack: boolean
  cart_snapshot_hash: string
  warnings: string[]
}

export interface OrderItemSnapshot {
  dish_id: string
  dish_name: string
  veg_type: VegType
  jain_friendly: boolean
  allergens: string[]
  unit_price: number
  quantity: number
  line_total: number
}

export interface Order {
  id: string
  user_id: string
  restaurant_id: string
  restaurant_name: string
  status: OrderStatus
  total_inr: number
  items_snapshot: OrderItemSnapshot[]
  eta_mins: number
  created_at: string
  updated_at: string
}

export interface ToolTrace {
  id: string
  name: string
  args: Record<string, unknown>
  status: 'running' | 'ok' | 'blocked' | 'error'
  error_code?: string | null
  result?: Record<string, unknown>
}

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant' | 'error' | 'status'
  content: string
  toolTraces: ToolTrace[]
  timestamp: string
  orderStatus?: OrderStatus
}

export interface ChatThreadSummary {
  thread_id: string
  title: string
  message_count: number
  updated_at?: string | null
}

export interface UserPreferences {
  order_count: number
  favorite_restaurant: { id: string; name: string; orders: number } | null
  top_dishes: Array<{
    dish_id: string
    dish_name: string
    restaurant_id: string
    restaurant_name: string
    count: number
  }>
  summary: string
}

export interface OrderStatusEvent {
  order_id: string
  status: OrderStatus
  eta_mins: number
  total_inr: number
  updated_at: string
}

export interface ApiErrorBody {
  code?: string
  message?: string
  details?: Record<string, unknown>
}
