import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import { getPublicEnv, isSupabasePublishableKeyConfigured } from "./env";

let browserClient: SupabaseClient | null = null;

/**
 * Return singleton browser Supabase Auth client when publishable key is configured.
 * Uses only public URL and publishable key; never holds privileged secrets.
 */
export function getSupabaseBrowserClient(): SupabaseClient | null {
  if (!isSupabasePublishableKeyConfigured()) {
    return null;
  }
  if (!browserClient) {
    const { supabaseUrl, supabasePublishableKey } = getPublicEnv();
    browserClient = createClient(supabaseUrl, supabasePublishableKey, {
      auth: {
        persistSession: true,
        autoRefreshToken: true,
        detectSessionInUrl: true,
      },
    });
  }
  return browserClient;
}

export function resetSupabaseBrowserClientForTests(): void {
  browserClient = null;
}
