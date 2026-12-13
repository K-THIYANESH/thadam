export type NavPage =
  | 'Overview'
  | 'Investigations'
  | 'Media Analysis'
  | 'Visual Forensics'
  | 'Audio Intelligence'
  | 'Claim Verification'
  | 'Social Intelligence'
  | 'Provenance'
  | 'Evidence Vault'
  | 'Reports'
  | 'SimuSocial'
  | 'Analytics'
  | 'Team Management'
  | 'Settings';

export interface UserProfile {
  id: string;
  email: string;
  username: string;
  full_name: string;
  role: string;
  organization_id: string | null;
  is_active: boolean;
  email_verified: boolean;
  permissions: string[];
  created_at: string;
  last_login_at: string | null;
}

export type AnyRecord = Record<string, any>;


export interface User {
  id: string;
  username: string;
  full_name?: string;
  email?: string;
  role: string;
}

export interface Investigation {
  id: string;
  title?: string;
  description?: string;
  status: string;
  verdict?: string;
  summary?: string;
  media_id?: string;
  source_url?: string;
  claim_text?: string;
  submitted_url?: string;
  submitted_claim?: string;
  created_at?: string;
}
