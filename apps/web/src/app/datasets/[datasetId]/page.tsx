import { AppShell } from "@/components/AppShell";
import { DatasetDetailWorkspace } from "@/components/DatasetDetailWorkspace";

export default async function DatasetDetailPage({
  params,
}: {
  params: Promise<{ datasetId: string }>;
}) {
  const { datasetId } = await params;
  return (
    <AppShell>
      <DatasetDetailWorkspace datasetId={datasetId} />
    </AppShell>
  );
}
