import {CollaborationSplitClient} from "@/components/CollaborationSplitClient";

export default function CollaborationSplitPage({params}:{params:Promise<{eventId:string}>}){
  return <CollaborationSplitClient params={params}/>;
}
