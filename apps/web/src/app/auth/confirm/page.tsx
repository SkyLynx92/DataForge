import { AppShell } from "@/components/AppShell";
import { AuthConfirmPanel } from "@/components/AuthConfirmPanel";

export default function AuthConfirmPage() {
  return (
    <AppShell>
      <div className="py-4">
        <AuthConfirmPanel />
      </div>
    </AppShell>
  );
}
