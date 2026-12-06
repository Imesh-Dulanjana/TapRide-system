export type Role = 'passenger' | 'conductor' | 'driver' | 'owner' | 'admin';

export interface Me {
  id: number;
  role: Role;
  full_name: string;
  email: string | null;
  mobile: string;
  nic: string | null;
  status: string;
  must_change_password: boolean;
  passenger?: { id: number; has_pass_key: boolean };
  crew?: { id: number; crew_role: 'conductor' | 'driver'; license_number: string | null };
  owner?: { id: number; business_name: string; status: string; review_note?: string | null };
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_at: string;
  user: Me;
}

export interface OtpResponse {
  otp_sent: boolean;
  dev_otp?: string;
  message?: string;
  mobile?: string;
}

export interface WalletSnapshot {
  wallet_id: number;
  balance: number;
  held_balance: number;
  available_balance: number;
  currency: string;
  status: string;
  updated_at: string | null;
}

export interface StageRef {
  id: number;
  name: string;
}

export interface JourneyPayload {
  id: number;
  reference: string;
  status: 'initiated' | 'in_progress' | 'completed' | 'exception';
  bus: { id: number; plate_number: string } | null;
  route: { id: number; route_code: string; name: string };
  entry_stage: StageRef;
  exit_stage: StageRef | null;
  entry_method: string;
  exit_method: string | null;
  entry_time: string;
  exit_time: string | null;
  hold_amount: number;
  fare_amount: number | null;
  exception_reason: string | null;
  receipt_number: string | null;
}

export interface ReceiptInfo {
  receipt_number: string;
  issued_at: string;
  fare_amount: number;
  hold_amount: number;
  released_amount: number;
  balance_after: number;
}

export interface Stage {
  id: number;
  stage_order: number;
  name: string;
  distance_from_origin_km: number | null;
  is_active: boolean;
}

export interface RouteInfo {
  id: number;
  route_code: string;
  name: string;
  origin: string | null;
  destination: string | null;
  distance_km: number | null;
  status: string;
  max_fare_override: number | null;
  max_fare: number | null;
  stages: Stage[];
  fares?: { id: number; entry_stage_id: number; exit_stage_id: number; fare: number; effective_from: string }[];
}

export interface QrToken {
  token: string;
  expires_at: number;
  expires_in: number;
  svg: string;
  kind?: string;
  stage_id?: number;
  stage_name?: string | null;
  plate_number?: string;
}

export interface Paged<T> {
  items: T[];
  page: number;
  page_size: number;
  has_more: boolean;
  next_page: number | null;
}

export const ROLE_HOME: Record<Role, string> = {
  passenger: '/passenger',
  conductor: '/conductor',
  driver: '/driver',
  owner: '/owner',
  admin: '/admin',
};

export const ROLE_LABEL: Record<Role, string> = {
  passenger: 'Passenger',
  conductor: 'Conductor',
  driver: 'Driver',
  owner: 'Bus Owner',
  admin: 'Administrator',
};
