import { Suspense } from "react";

import { CandidateScreen } from "../../c/[id]/candidate";

export default function CandidatePage() {
  return (
    <Suspense>
      <CandidateScreen preview />
    </Suspense>
  );
}
