import type {Metadata} from "next";
import {CollaborationClient} from "@/components/CollaborationClient";

export const metadata:Metadata={title:"Event collaborations",robots:{index:false,follow:false}};
export default function CollaborationDashboard(){return <CollaborationClient/>;}
