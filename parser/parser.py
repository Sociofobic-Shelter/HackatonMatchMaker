from devpost_api import DevpostClient

client = DevpostClient()

for project in client.iter_hackathons(status="open"):
    print(project,'\n')
