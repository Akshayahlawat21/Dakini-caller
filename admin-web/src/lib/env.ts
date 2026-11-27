/** Public frontend configuration (NO privileged secrets permitted). */

const PLACEHOLDER_MARKERS = [
  "",
  "<REQUIRED_SUPABASE_PUBLISHABLE_KEY>",
  "REPLACE_WITH_SUPABASE_PUBLISHABLE_KEY",
];

export interface PublicEnv {
  supabaseUrl: string;
  supabasePublishableKey: string;
  apiBaseUrl: string;
}

export function getPublicEnv(): PublicEnv {
  return {
    supabaseUrl:
      process.env.NEXT_PUBLIC_SUPABASE_URL?.trim() ||
      "https://aknvkjahehhbdgdlzlgx.supabase.co",
    supabasePublishableKey:
      process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY?.trim() || "",
    apiBaseUrl: (
      process.env.NEXT_PUBLIC_API_BASE_URL?.trim() ||
      "http://127.0.0.1:8000/api/v1"
    ).replace(/\/+$/, ""),
  };
}

export function isSupabasePublishableKeyConfigured(): boolean {
  const { supabaseUrl, supabasePublishableKey } = getPublicEnv();
  return (
    Boolean(supabaseUrl) &&
    !PLACEHOLDER_MARKERS.includes(supabasePublishableKey)
  );
}
