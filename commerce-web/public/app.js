"use strict";
const el = id => document.getElementById(id);
const money = value => new Intl.NumberFormat("en-US",{style:"currency",currency:"USD"}).format(value);
const fmt = n => n.toLocaleString("en-US");
const titles = {overview:"Commerce overview",orders:"Order ledger",markets:"Global markets",inventory:"Inventory overview"};
const palette = {AMER:"#aafa81",EMEA:"#af9bff",APAC:"#7be1e1",Unspecified:"#9aa79c"};
function route(){
  const key = Object.hasOwn(titles,location.hash.slice(1)) ? location.hash.slice(1) : "overview";
  el("title").textContent=titles[key]; document.title=titles[key]+" · ShopLite";
  for(const k of Object.keys(titles)) el(k).hidden=k!==key && !(key==="overview" && k==="orders");
  document.querySelectorAll("nav a").forEach(a=>{if(a.hash==="#"+key)a.setAttribute("aria-current","page");else a.removeAttribute("aria-current")});
}
function node(tag,value,cls){
  const n=document.createElement(tag); if(value!=null)n.textContent=value;if(cls)n.className=cls;return n;
}
function tile(name,value,period){
  const n=node("div",null,"tile");n.append(node("p",name),node("strong",value),node("small",period));return n;
}
function row(values){const tr=node("tr");for(const value of values){const td=node("td");td.append(value);tr.append(td)}return tr}
function bar(name,value,ratio,color){
  const wrap=node("div"), line=node("div",null,"marketline"), track=node("div",null,"track"),fill=node("i");
  line.append(node("span",name),node("b",value));fill.style.width=Math.min(100,100*ratio)+"%";fill.style.background=color;
  track.append(fill);wrap.append(line,track);return wrap;
}
function render(rows){
  const series=name=>rows.filter(r=>r.metric.__name__==="shoplite_retail_"+name);
  const num=r=>Number(r.value[1]);
  const total=name=>{const r=series(name)[0];if(!r)throw Error("Missing "+name);return num(r)};
  const rejected = rows.find(r=>r.metric.__name__==="shoplite_low_stock_rejections");
  const rejectionTile = tile("Low-stock rejections",rejected ? fmt(num(rejected)) : "Unavailable","Since Order Service restart");
  rejectionTile.classList.add("rejections");
  el("kpis").replaceChildren(tile("Booked sales",money(total("sales_value")),"All placed orders"),tile("Successful orders",fmt(total("orders")),"All time"),rejectionTile,tile("Orders today",fmt(total("orders_today")),"Toronto calendar day"),tile("Orders this month",fmt(total("orders_month")),"Month to date"));
  const days=series("daily_orders").sort((a,b)=>a.metric.day.localeCompare(b.metric.day)),peak=Math.max(1,...days.map(num));
  el("activity").replaceChildren(...days.map(r=>{const n=node("div",null,"column"),i=node("i");i.style.height=String(num(r)/peak*66)+"%";n.title=r.metric.day+" · "+num(r)+" orders";n.append(node("b",num(r)),i,node("span",r.metric.day.slice(5)));return n}));
  const sales=series("region_sales").sort((a,b)=>num(b)-num(a)), counts=new Map(series("region_orders").map(r=>[r.metric.region,num(r)]));
  el("regions").replaceChildren(...sales.map(r=>bar(r.metric.region,money(num(r)),num(r)/Math.max(total("sales_value"),1),palette[r.metric.region])));
  el("marketrows").replaceChildren(...sales.map(r=>{const count=counts.get(r.metric.region);return row([r.metric.region,fmt(count),money(num(r)),count?money(num(r)/count):"—"])}));
  const latest=series("recent_order_value").sort((a,b)=>Date.parse(b.metric.placed_at)-Date.parse(a.metric.placed_at)||Number(b.metric.order_id)-Number(a.metric.order_id));
  el("receipts").replaceChildren(...latest.map(r=>row(["#"+r.metric.order_id,new Date(r.metric.placed_at).toLocaleString("en-CA",{timeZone:"America/Toronto",month:"short",day:"numeric",hour:"2-digit",minute:"2-digit"}),r.metric.region,node("span","Placed","placed"),money(num(r))])));
  if(!latest.length)el("receipts").append(row(["No placed orders yet."]));
  const cats=series("category_products").sort((a,b)=>num(b)-num(a)),products=cats.reduce((sum,r)=>sum+num(r),0);
  el("stock").replaceChildren(tile("Available units",fmt(total("units_available")),"Current inventory"),tile("Sold-out products",fmt(total("out_of_stock")),"Zero available units"),tile("Catalog products",fmt(products),"All categories"));
  el("categories").replaceChildren(...cats.map(r=>bar(r.metric.category,fmt(num(r)),num(r)/Math.max(products,1),"#acfa7d")));
}
let busy=false;
async function refresh(){
  if(busy)return;busy=true; el("refresh").disabled=true;
  try{const res=await fetch("/api/overview",{cache:"no-store",signal:AbortSignal.timeout(9000)});if(!res.ok)throw Error();render(await res.json());
    el("status").textContent="Live data";el("status").className="status live";el("notice").textContent="";el("updated").textContent="Checked "+new Date().toLocaleTimeString();}
  catch{el("status").className="status";el("status").textContent="Offline";el("notice").textContent="Live data is unavailable. Refresh to reconnect."}
  finally{busy=false;el("refresh").disabled=false}
}
addEventListener("hashchange",route);el("refresh").addEventListener("click",refresh);route();refresh();setInterval(refresh,15000);
