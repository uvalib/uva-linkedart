"""
Author: Ethan Gruber
Date modified: December 2026
Function: Simple Python Flask webapp to serve as a layer over SPARQL
"""

import math, requests
from flask import Flask, render_template, request, Response
from geomet import wkt
from rdflib import Graph
from werkzeug.middleware.proxy_fix import ProxyFix
import werkzeug.exceptions 

#import local SPARQL queries
from query_sparql import execute_query

session = requests.Session()

SPARQL_ENDPOINT = "http://localhost:3030/uvalib/query"
LIMIT = 10

app = Flask(__name__)
app.wsgi_app = ProxyFix(
    app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1
)

#-------------------
# PAGES
#-------------------
@app.route('/')
@app.route('/home')
def index():
    page = request.args.get('page', 1, type=int)  # Get page number from query params (default = 1)
    offset = (page - 1) * LIMIT
    
    count_response = execute_query(params={"model": "get_objects_count"})
    count = int(count_response["results"]["bindings"][0]["count"]["value"])
    last = math.ceil(count / LIMIT)
    
    results = execute_query(params={"model": "get_objects", "offset": offset})
    
    return render_template('page.html', page="index", data=results, limit=LIMIT, count=count, page_num=page, last=last)

@app.route('/object')
def page_object():
    #uri = "https://search.lib.virginia.edu/sources/images/items/u1002440"
    uri = request.args.get('uri')
    
    
    if uri is None:
        return handle_bad_request(e="Object URI not set")
    
    if uri:
        hasCoords = False
        metadata = {}
        types = {}
        places = {}
        creators = {}
        
        has_coords_response = execute_query(params={"model": "object_has_coords", "object_uri": uri})
        hasCoords = has_coords_response["boolean"]
        
        results = execute_query(params={"model": "get_object", "object_uri": uri})
        
        #ttl = get_object(uri)
        #metadata["ttl"] = ttl
        
        if "results" in results:
        
            for row in results["results"]["bindings"]:
                if "object" not in metadata:
                    metadata["uri"] = row["object"]["value"]
                if "label" not in metadata:
                    metadata["label"] = row["label"]["value"]        
                if "manifest" not in metadata and "manifest" in row:
                    metadata["manifest"] = row["manifest"]["value"]
                if "webpage" not in metadata and "webpage" in row:
                    metadata["webpage"] = row["webpage"]["value"]
                if "type" in row:
                    if row["type"]["value"] not in types:
                        types[row["type"]["value"]] = row["typeLabel"]["value"]
                if "place" in row:
                    if row["place"]["value"] not in places:
                        places[row["place"]["value"]] = {"label": row["placeLabel"]["value"]}                        
                if "creator" in row:
                    if row["creator"]["value"] not in creators:
                        creators[row["creator"]["value"]] = {"label" : row["creatorLabel"]["value"]}
                        
                        if "technique" in row:
                            creators[row["creator"]["value"]]["technique"] = row["technique"]["value"]
                            creators[row["creator"]["value"]]["techniqueLabel"] = row["techniqueLabel"]["value"]
                    
            if len(types) > 0:
                metadata["types"] = types
            if len(places) > 0:                
                metadata["places"] = places
            if len(creators) > 0:
                metadata["creators"] = creators
            
            return render_template('page.html', page="object", data=metadata, hasCoords=hasCoords)
        
        else:
            return render_template('page.html', page="index", data=None) 
        
    else:
        return render_template('page.html', page="index", data=None) 
  
#-------------------
# APIs
#-------------------  
@app.route('/getGeo')
def generate_geojson():
    uri = request.args.get('uri')
    
    #choose which query to execute, one for a specific object URI, or all objects in the endpoint
    if uri:
        results = execute_query({"model": "get_places", "object_uri": uri})   
        maxCount = None
        grade = None     
    else:
        results = execute_query({"model": "get_places"})
        maxCount = int(results["results"]["bindings"][0]["count"]["value"])
        grade = math.ceil(maxCount / 5)
        
    #process results    
    geoJson = {"type" : "FeatureCollection"}
    features = []
        
    for row in results["results"]["bindings"]:
        if "prodPlace" in row:            
            feature = {"type": "Feature", "name": row["prodPlaceLabel"]["value"]}
            geometry = wkt.loads(row["prodPlaceCoords"]["value"])
            feature["geometry"] = geometry
            feature["properties"] = {"toponym": row["prodPlaceLabel"]["value"], "gazetteer_uri": row["prodPlace"]["value"], "type": "productionPlace"}
            if "count" in row:
                count = int(row["count"]["value"])
                radius = derive_radius(count, grade)
                
                feature["properties"]["radius"] = radius
            else:
                 feature["properties"]["radius"] = 5
                 
            
            features.append(feature)
        elif "subjectPlace" in row:
            feature = {"type": "Feature", "name": row["subjectPlaceLabel"]["value"]}
            geometry = wkt.loads(row["subjectPlaceCoords"]["value"])
            feature["geometry"] = geometry
            feature["properties"] = {"toponym": row["subjectPlaceLabel"]["value"], "gazetteer_uri": row["subjectPlace"]["value"], "type": "subjectPlace"}
            if "count" in row:
                count = int(row["count"]["value"])
                radius = derive_radius(count, grade)
                
                feature["properties"]["radius"] = radius
            else:
                 feature["properties"]["radius"] = 5
            
            features.append(feature)
    
    geoJson["features"] = features
    
    return geoJson    

#-------------------
# ERROR HANDLING
#-------------------
@app.errorhandler(werkzeug.exceptions.BadRequest)
def handle_bad_request(e):
    return 'bad request!', 400

#-------------------
# HELPERS
#-------------------
def derive_radius(count, grade):
    radius = 5
    
    if count <= grade: 
        radius = 5
    elif count > grade and count <= (grade * 2):
        radius = 10
    elif count > (grade * 2) and count <= (grade * 3):
        radius = 15
    elif count > (grade * 3) and count <= (grade * 4):
        radius = 20
    elif count > (grade * 4):
        radius = 25
    else:
        radius = 5
        
    return radius


if __name__ == '__main__':
    app.run(port=5000,debug=True,use_reloader=True)

