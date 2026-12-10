import { AppShell } from "@/components/AppShell";
import { AuthCallbackPanel } from "@/components/AuthCallbackPanel";

export default function AuthCallbackPage() {
  return (
    <AppShell>
      <div className="py-4">
        <AuthCallbackPanel />
      </div>
    </AppShell>
  );
}
