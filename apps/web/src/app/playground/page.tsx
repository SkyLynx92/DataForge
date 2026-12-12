import { Suspense } from "react";

import { AppShell } from "@/components/AppShell";
import { PlaygroundWorkspace } from "@/components/PlaygroundWorkspace";

export default function PlaygroundPage() {
  return (
    <AppShell>
      <Suspense
        fallback={
          <div className="rounded-xl border border-[#E4DFD3] bg-[#FCFBF8] p-6 text-sm text-[#5E5A50] dark:border-[#2A2A2A] dark:bg-[#171717] dark:text-[#898989]">
            Loading Playground…
          </div>
        }
      >
        <PlaygroundWorkspace />
      </Suspense>
    </AppShell>
  );
}
