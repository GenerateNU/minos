import { Suspense } from "react";

import { Console } from "./console";

export default function ConsolePage() {
  return (
    <Suspense>
      <Console />
    </Suspense>
  );
}
