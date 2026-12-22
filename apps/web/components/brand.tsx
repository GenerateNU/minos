import Image from "next/image";

export function Brand() {
  return (
    <span className="flex items-center gap-[0.3em] font-serif">
      <Image src="/icon.svg" alt="" width={32} height={32} className="size-[1em]" />
      Minos
    </span>
  );
}
