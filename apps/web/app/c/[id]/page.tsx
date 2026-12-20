import { Suspense } from "react";

import { CandidateScreen } from "./candidate";

export default function CandidatePage() {
  return (
    <Suspense>
      <CandidateScreen />
    </Suspense>
  );
}
