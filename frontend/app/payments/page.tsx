import type {Metadata} from "next";
import {BuyerPaymentsClient} from "@/components/BuyerPaymentsClient";

export const metadata:Metadata={title:"Payments & refunds",robots:{index:false,follow:false}};
export default function PaymentsPage(){return <BuyerPaymentsClient/>;}
