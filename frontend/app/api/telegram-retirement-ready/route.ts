import {NextResponse} from "next/server";

// Non-sensitive release marker checked by the retirement announcement worker.
export const dynamic = "force-dynamic";
export function GET(){
  return NextResponse.json({telegram_migration_ready:true,version:1},{
    headers:{"Cache-Control":"no-store"}
  });
}
