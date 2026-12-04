import { AppShell } from "@/components/AppShell";
import { AuthForm } from "@/components/AuthForm";

export default function AuthPage() {
  return (
    <AppShell>
      <div className="py-4">
        <AuthForm />
      </div>
    </AppShell>
  );
}
