/** Match the server's Czech IČO checksum validation before submitting billing details. */
export function validCzechIco(value:string):boolean {
  if(!/^[0-9]{8}$/.test(value))return false;
  const sum=[8,7,6,5,4,3,2].reduce((total,weight,index)=>
    total+Number(value[index])*weight,0);
  const remainder=sum%11;
  const check=remainder===0?1:remainder===1?0:11-remainder;
  return Number(value[7])===check;
}

export type FinanceProfileInputError="name"|"ico"|"dic";

export function financeProfileInputError(name:string,ico:string,dic:string):FinanceProfileInputError|null {
  if(name.trim().length<2)return "name";
  if(!validCzechIco(ico.trim()))return "ico";
  const vatId=dic.trim().toUpperCase();
  if(vatId&&!/^[A-Z0-9]{3,32}$/.test(vatId))return "dic";
  return null;
}
