import type { EmailOtpType } from "@supabase/supabase-js";

const VALID_OTP_TYPES = new Set<EmailOtpType>([
  "signup",
  "email",
  "magiclink",
  "recovery",
  "invite",
  "email_change",
]);

export type AuthConfirmParams =
  | {
      mode: "error";
      errorCode: string | null;
      errorDescription: string | null;
      friendlyMessage: string;
    }
  | {
      mode: "token_hash";
      tokenHash: string;
      otpType: EmailOtpType;
    }
  | {
      mode: "pkce_code";
      code: string;
    }
  | {
      mode: "none";
    };

export function formatAuthConfirmError(
  errorCode: string | null,
  rawMessage: string | null,
): string {
  const normalizedCode = (errorCode ?? "").trim().toLowerCase();
  const normalizedMessage = (rawMessage ?? "").trim().toLowerCase();

  if (
    normalizedMessage.includes("code verifier") ||
    normalizedMessage.includes("code_verifier") ||
    normalizedMessage.includes("both auth code and code verifier")
  ) {
    return (
      "Your email address may already be confirmed, but this link was opened in a different " +
      "browser or device than where you signed up. Please sign in with your email and password."
    );
  }

  if (
    normalizedCode === "otp_expired" ||
    normalizedMessage.includes("expired") ||
    normalizedMessage.includes("invalid or has expired")
  ) {
    return (
      "This confirmation link has expired or was already used (for example, by an email " +
      "security scanner). Request a new confirmation email below."
    );
  }

  if (normalizedCode === "access_denied") {
    return (
      "Email confirmation could not be completed. The link may be invalid or already used. " +
      "Request a new confirmation email below."
    );
  }

  if (normalizedMessage.includes("already confirmed")) {
    return "Your email address is already confirmed. You can sign in to your Zelphi account.";
  }

  if (rawMessage && rawMessage.trim().length > 0) {
    return rawMessage.trim();
  }

  return "Unable to verify this confirmation link. Please request a new confirmation email.";
}

function parseParamMap(search: string, hash: string): URLSearchParams {
  const merged = new URLSearchParams();
  const cleanSearch = search.startsWith("?") ? search.slice(1) : search;
  const cleanHash = hash.startsWith("#") ? hash.slice(1) : hash;

  for (const source of [cleanSearch, cleanHash]) {
    if (!source) continue;
    const params = new URLSearchParams(source);
    params.forEach((value, key) => {
      if (!merged.has(key)) {
        merged.set(key, value);
      }
    });
  }
  return merged;
}

export function parseAuthConfirmParams(search: string, hash: string): AuthConfirmParams {
  const params = parseParamMap(search, hash);

  const error = params.get("error")?.trim() ?? "";
  const errorCode = params.get("error_code")?.trim() || null;
  const errorDescription = params.get("error_description")?.trim() || null;
  if (error || errorCode || errorDescription) {
    return {
      mode: "error",
      errorCode,
      errorDescription,
      friendlyMessage: formatAuthConfirmError(errorCode, errorDescription ?? error),
    };
  }

  const tokenHash = params.get("token_hash")?.trim() ?? "";
  if (tokenHash) {
    const rawType = (params.get("type")?.trim() ?? "") as EmailOtpType;
    if (!VALID_OTP_TYPES.has(rawType)) {
      return {
        mode: "error",
        errorCode: "invalid_otp_type",
        errorDescription: "Invalid or unsupported confirmation link type.",
        friendlyMessage: formatAuthConfirmError(
          "invalid_otp_type",
          "This confirmation link is missing a valid verification type. Request a new link below.",
        ),
      };
    }
    return {
      mode: "token_hash",
      tokenHash,
      otpType: rawType,
    };
  }

  const code = params.get("code")?.trim() ?? "";
  if (code) {
    return {
      mode: "pkce_code",
      code,
    };
  }

  return { mode: "none" };
}
