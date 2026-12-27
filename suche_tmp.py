import json,time,base64,urllib.parse,urllib.request
def h(u):
    for i in range(4):
        try:return json.load(urllib.request.urlopen(u,timeout=25))["results"]
        except Exception as e:print("@@E",e);time.sleep(8)
    return []
for n in("KAZU","Azu","Mokka","youknowmvp"):
    r=h("https://itunes.apple.com/search?entity=musicArtist&country=DE&limit=60&term="+urllib.parse.quote(n));time.sleep(3)
    g=[x for x in r if x["artistName"].casefold()==n.casefold()]
    print("@@N",n,len(r),len(g))
    for x in g[:14]:
        al=[a for a in h(f"https://itunes.apple.com/lookup?id={x['artistId']}&entity=album&country=DE&limit=200&sort=recent") if a.get("wrapperType")=="collection"];time.sleep(3)
        al.sort(key=lambda a:a["releaseDate"],reverse=True)
        print("@@A",x["artistId"],x["artistName"],x.get("primaryGenreName"),len(al),[(a["collectionName"],a["artistName"],a["releaseDate"][:10]) for a in al[:7]])
