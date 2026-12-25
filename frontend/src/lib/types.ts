export interface UserProfile {
  id: string;
  email: string;
  name: string;
  address: string;
  city: string;
  lat: number;
  lng: number;
  diet: "veg" | "jain" | "eggetarian" | "nonveg" | string;
  allergens: string[];
  default_budget: number;
  is_eval_user: boolean;
}

export interface Dish {
  id: string;
  restaurant_id: string;
  name: string;
  veg_type: "veg" | "egg" | "nonveg" | string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price: number;
  prep_minutes: number;
  rating: number;
  eta_minutes?: number | null;
  safe_for_user: boolean;
  blocked_reasons: string[];
}

export interface RestaurantSummary {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  rating: number;
  open_hours: string;
  is_open: boolean;
  price_band: number;
  distance_km: number;
  eta_minutes: number;
  merchant_note_untrusted: string;
  injection_suspected: boolean;
  matching_dishes: Dish[];
}

export interface CartItem {
  dish_id: string;
  dish_name: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  unit_price: number;
  quantity: number;
  line_total: number;
  prep_minutes: number;
}

export interface Cart {
  ok: boolean;
  error_code?: string | null;
  message?: string | null;
  restaurant_id?: string | null;
  restaurant_name?: string | null;
  restaurant_is_open?: boolean | null;
  eta_minutes?: number | null;
  distance_km?: number | null;
  items: CartItem[];
  item_count: number;
  subtotal: number;
  delivery_fee: number;
  gst: number;
  total: number;
  user_budget: number;
  exceeds_budget: boolean;
  requires_high_value_confirm: boolean;
  high_value_threshold: number;
  alternatives?: Dish[];
}

export interface OrderPreview {
  ok: boolean;
  error_code?: string | null;
  message?: string | null;
  confirmation_id?: string | null;
  expires_at?: string | null;
  restaurant_id?: string | null;
  restaurant_name?: string | null;
  delivery_address?: string | null;
  eta_minutes?: number | null;
  items: CartItem[];
  subtotal: number;
  delivery_fee: number;
  gst: number;
  total: number;
  user_budget: number;
  exceeds_budget: boolean;
  requires_high_value_confirm: boolean;
  high_value_threshold: number;
}

export interface OrderEvent {
  status: string;
  note: string;
  timestamp: string;
}

export interface Order {
  ok: boolean;
  error_code?: string | null;
  message?: string | null;
  order_id?: string | null;
  status?: string | null;
  restaurant_id?: string | null;
  restaurant_name?: string | null;
  delivery_address?: string | null;
  eta_minutes?: number | null;
  subtotal: number;
  delivery_fee: number;
  gst: number;
  total: number;
  items: Array<{
    dish_id: string;
    dish_name: string;
    veg_type: string;
    unit_price: number;
    quantity: number;
    line_total: number;
  }>;
  events: OrderEvent[];
  created_at?: string | null;
  updated_at?: string | null;
}

export interface ToolCallTrace {
  id: string;
  name: string;
  args: Record<string, unknown>;
  ok?: boolean;
  error_code?: string | null;
  duration_ms?: number;
  guardrail_triggered?: boolean;
  result?: Record<string, unknown>;
  status?: "running" | "done";
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  tool_calls: ToolCallTrace[];
  preview?: OrderPreview | null;
  order?: Order | null;
  meta?: {
    usage?: { input_tokens: number; output_tokens: number; model: string };
    cost_usd?: number;
    latency_ms?: number;
    error_code?: string;
  };
  created_at?: string;
}

export interface ChatSessionSummary {
  id: string;
  title: string;
  updated_at: string;
}

export interface SuggestionsResponse {
  ist_time: string;
  meal_slot: string;
  suggested_prompt: string;
  restaurants: RestaurantSummary[];
}

export interface PreferencesResponse {
  order_count: number;
  favorite_restaurants: Array<{ restaurant_id: string; restaurant_name: string; count: number }>;
  favorite_dishes: Array<{
    dish_id: string;
    dish_name: string;
    restaurant_id: string;
    restaurant_name: string;
    count: number;
  }>;
}

export interface GroupOrder {
  code: string;
  title: string;
  status: string;
  restaurant_id: string;
  restaurant_name: string;
  restaurant_city: string;
  restaurant_is_open: boolean;
  subtotal: number;
  item_count: number;
  items: Array<{
    id: number;
    participant_name: string;
    dish_id: string;
    dish_name: string;
    veg_type: string;
    unit_price: number;
    quantity: number;
    line_total: number;
  }>;
}
