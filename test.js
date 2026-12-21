const assert=require('node:assert/strict')
const fs=require('node:fs')
global.window=global
global.location={protocol:'file:'}
const fields={}
global.document={getElementById(id){return fields[id]??=global[id]={value:'',style:{},showModal(){},close(){}}}}
const html=fs.readFileSync('index.html','utf8')
for(let m of html.matchAll(/\bid="?(\w+)/g))document.getElementById(m[1])
eval(html.split('<script>')[1].split('</script>')[0].replace(/start\(\)\s*$/,'')+`
render()
assert.equal(rows.length,98)
assert.equal(groups.length,4)
profile(0)
assert(content.innerHTML.includes('31%'))
for(current=1;current<=6;current++)draw()
current=2;draw();$('query').value='Эдийн засаг';archive();assert.equal(filtered.length,25)
period.value='2027-02';platform.value='Facebook';render()
assert(rows.length&&rows.every(r=>r[2].startsWith(period.value)&&r[1]===platform.value))
let ad=['Тест','Facebook','2027-01-01',9100,'https://example.org/a']
assert.throws(()=>loadData([ad,ad]))
assert.throws(()=>loadData([[...ad.slice(0,4),'javascript:1']]))
assert.throws(()=>loadData([[...ad.slice(0,3),-1,ad[4]]]))
loadData([ad]);assert.equal(sum(rows),9100);assert.equal(poll,null)
validatePoll({org:'Тест',url:ad[4],date:'2027-02-01',previous:'2027-01-01',size:100,results:[['Тест',20,25]]})
console.log('Dashboard checks passed')
`)
