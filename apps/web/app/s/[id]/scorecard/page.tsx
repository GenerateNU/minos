import { Suspense } from "react";

import { ScorecardView } from "./scorecard";

export default function ScorecardPage() {
  return (
    <Suspense>
      <ScorecardView />
    </Suspense>
  );
}
