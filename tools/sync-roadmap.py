import json, os, pathlib, urllib.request, datetime, time

ROOT = pathlib.Path(__file__).resolve().parents[1]
features = json.loads((ROOT / "roadmap/features.json").read_text())
token = os.environ["ROADMAP_TOKEN"]
seed = os.environ.get("SEED", "false") == "true"
def graphql(query, variables):
    req = urllib.request.Request("https://api.github.com/graphql", data=json.dumps({"query":query,"variables":variables}).encode(), headers={"Authorization":"Bearer "+token,"Content-Type":"application/json","User-Agent":"Spoolwarden-roadmap"})
    with urllib.request.urlopen(req, timeout=45) as response:
        data=json.load(response)
    if data.get("errors"): raise RuntimeError(str(data["errors"]))
    return data["data"]
repo=graphql("""query { repository(owner:"thompsonfabco",name:"Spoolwarden") { id hasDiscussionsEnabled discussionCategories(first:50){nodes{id name}} }}""",{})["repository"]
if not repo["hasDiscussionsEnabled"]: raise RuntimeError("Enable Discussions in Spoolwarden settings first.")
category=next((x for x in repo["discussionCategories"]["nodes"] if x["name"].lower()=="ideas"),None)
if not category: raise RuntimeError("Create the Ideas discussion category first.")
existing=[]
cursor=None
while True:
    page=graphql("""query($cursor:String,$category:ID!){repository(owner:"thompsonfabco",name:"Spoolwarden"){discussions(first:100,after:$cursor,categoryId:$category){nodes{id title body url upvoteCount} pageInfo{hasNextPage endCursor}}}}""",{"cursor":cursor,"category":category["id"]})["repository"]["discussions"]
    existing.extend(page["nodes"])
    if not page["pageInfo"]["hasNextPage"]: break
    cursor=page["pageInfo"]["endCursor"]
out={}
for feature in features:
    marker="<!-- spoolwarden-roadmap:"+feature["id"]+" -->"
    found=next((d for d in existing if marker in d["body"]),None)
    if not found:
        found=next((d for d in existing if d["title"].strip().casefold()==feature["title"].strip().casefold()),None)
    if not found and seed:
        body=feature["description"]+"\n\nCategory: "+feature["category"]+"\n\nUpvote this discussion if you would find this feature useful. Votes guide priorities but do not guarantee implementation. [Roadmap](https://thompsonfabco.com/roadmap/)\n\n"+marker
        found=graphql("""mutation($input:CreateDiscussionInput!){createDiscussion(input:$input){discussion{id title body url upvoteCount}}}""",{"input":{"repositoryId":repo["id"],"categoryId":category["id"],"title":feature["title"],"body":body}})["createDiscussion"]["discussion"]
        existing.append(found)
        time.sleep(2)
    if found: out[feature["id"]]={"url":found["url"],"votes":found["upvoteCount"]}
target=ROOT/"roadmap/votes.json"
target.write_text(json.dumps({"updated":datetime.datetime.now(datetime.timezone.utc).isoformat(),"features":out},indent=2)+"\n")
print(f"Synced {len(out)} of {len(features)} proposals.")
if seed and len(out)!=len(features): raise RuntimeError("Not all proposals mapped.")
