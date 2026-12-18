"""
Author: Ethan Gruber
Date modified: December 2026
Function: Simple Python Flask webapp to serve as a layer over SPARQL
"""

import math, requests, sys
from flask import Flask, render_template, request, Response
from geomet import wkt
from rdflib import Graph, Namespace, URIRef
from rdflib.namespace import RDF, XSD, RDFS, DC, SKOS
from werkzeug.middleware.proxy_fix import ProxyFix
import werkzeug.exceptions 
#import local SPARQL queries
from query_sparql import execute_query

CRM = Namespace('http://www.cidoc-crm.org/cidoc-crm/')
LA = Namespace('https://linked.art/ns/terms/')

session = requests.Session()

SPARQL_SERVER = "http://localhost:3030/"
SPARQL_ENDPOINT = f"{SPARQL_SERVER}uvalib/query"
LIMIT = 10    

#exit application if the SPARQL server is not up
try:
    requests.get(SPARQL_SERVER + "$/ping", timeout=1)
except:
    sys.exit(f"SPARQL endpoint unavailable: {SPARQL_SERVER}")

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
    
    return render_template('page.html', page="index")

@app.route('/entity')
def page_entity():
    uri = request.args.get('uri')
    
    metadata = {"uri": uri}
    equivalent = []
    parents = []

    if uri is None:
        return handle_bad_request(e="Entity URI not set")
    
    g = Graph()
    results = execute_query(params={"model": "describe_resource", "resource_uri": uri})
    g.parse(data=results)
    
    #entity = URIRef(uri)
    
    for s, p, o in g:
        if p == RDFS.label:
            metadata["label"] = str(o)
        if p == LA.equivalent:
            equivalent.append(str(o))
        if p == CRM.P9_falls_within:
            parents.append(str(o))            
    
    if len(equivalent) > 0:
        metadata["equivalent"] = equivalent
        
    if len(parents) > 0:
        metadata["part_of"] = parents
    
    return render_template('entity.html', data=metadata)
    

@app.route('/object')
def page_object():
    uri = request.args.get('uri')    
    
    if uri is None:
        return handle_bad_request(e="Object URI not set")
    
    hasCoords = False
    metadata = {}
    types = {}
    places = {}
    creators = {}
    
    has_coords_response = execute_query(params={"model": "object_has_coords", "object_uri": uri})
    hasCoords = has_coords_response["boolean"]
    
    results = execute_query(params={"model": "get_object", "object_uri": uri})
    
    #if not results, return empty page
    if "results" not in results:
        return render_template('page.html', page="index", data=None) 
    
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
  
#-------------------
# APIs
#-------------------  
@app.route('/getGeo')
def generate_geojson():
    uri = request.args.get('uri')
    
    params = {"model": "get_places"}
    
    #choose which query to execute, one for a specific object URI, or all objects in the endpoint
    if uri:
        #get the resource at the URI to evaluate its class for constructing the geographic SPARQL query
        g = Graph()
        results = execute_query(params={"model": "describe_resource", "resource_uri": uri})
        g.parse(data=results)
        
        entity = URIRef(uri)
        
        if ((entity, RDF.type, URIRef("http://www.cidoc-crm.org/cidoc-crm/E22_Human-Made_Object")) in g) == True:
            params["object_uri"] = uri  
        elif ((entity, RDF.type, CRM.E55_Type ) in g) == True:
            type = g.value(entity, CRM.P2_has_type)
            #subject heading
            if str(type) == "http://vocab.getty.edu/aat/300265269":
                if (g.value(entity, CRM.P168_place_is_defined_by)):
                    #return GeoJSON directly without a broader query if child elements
                    return entity_to_geojson(uri, g)
                else:                    
                    params["subject"] = uri
            else:
                params["type"] = uri
        elif ((entity, RDF.type, CRM.E21_Person ) in g) or ((entity, RDF.type, CRM.E74_Group ) in g) == True:
            params["creator"] = uri
        elif ((entity, RDF.type, CRM.E53_Place ) in g) == True:
            params["place"] = uri
        
        results = execute_query(params=params)        
    else:
        results = execute_query(params=params)
        
    #process results    
    geoJson = {"type" : "FeatureCollection"}
    
    #construct GeoJSON for place SPARQL query that combines features for the place and any children it may have    
    if "place" in params:
        features = construct_geojson_for_place(results)
    else:
        features = construct_geojson(results)        
    
    geoJson["features"] = features
    
    return geoJson

def entity_to_geojson(uri, g):
    
    entity = URIRef(uri)
    coords = g.value(entity, CRM.P168_place_is_defined_by)
    label = g.value(entity, RDFS.label)
    
    return {"type" : "FeatureCollection", "features": 
        [
            {
                "type": "Feature",
                "geometry": wkt.loads(str(coords)),
                "name": label,
                "properties": {
                    "gazetteer_uri": uri,
                    "radius": 5,
                    "toponym": label,
                    "type": "place"
                }
            }
        ]
    }

#-------------------
# AJAX components
#-------------------
@app.route('/api/get_objects', methods=['GET', 'POST'])
def get_objects_ajax():
    uri = request.args.get('uri', '')
    page = request.args.get('page', 1, type=int)  # Get page number from query params (default = 1)
    offset = (page - 1) * LIMIT
    
    params = {"model": "get_objects", "offset": offset}
    count_params = {"model": "get_objects_count"}
    
    #choose which query to execute, one for a specific object URI, or all objects in the endpoint
    if len(uri) > 0:
        #get the resource at the URI to evaluate its class for constructing the geographic SPARQL query
        g = Graph()
        results = execute_query(params={"model": "describe_resource", "resource_uri": uri})
        g.parse(data=results)
        
        entity = URIRef(uri)
        
        if ((entity, RDF.type, CRM.E55_Type ) in g) == True:
            type = g.value(entity, CRM.P2_has_type)
            
            #subject heading
            if str(type) == "http://vocab.getty.edu/aat/300265269":
                params["subject"] = uri
                count_params["subject"] = uri
            else:
                params["type"] = uri
                count_params["type"] = uri
        elif ((entity, RDF.type, CRM.E21_Person ) in g) or ((entity, RDF.type, CRM.E74_Group ) in g) == True:
            params["creator"] = uri
            count_params["creator"] = uri
        elif ((entity, RDF.type, CRM.E53_Place ) in g) == True:
            params["place"] = uri
            count_params["place"] = uri     

    count_response = execute_query(params=count_params)
    
    if "results" not in count_response:
        return handle_bad_request(e="No results for query")    
    
    count = int(count_response["results"]["bindings"][0]["count"]["value"])
    last = math.ceil(count / LIMIT)
    
    #if count == 0:
    #    return "No objects associated with URI"
    
    response = execute_query(params=params)
    return render_template('get_objects.html', data=response, uri=uri, limit=LIMIT, count=count, page_num=page, last=last)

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

#construct GeoJSON for queries about a particular E53_Place
def construct_geojson_for_place(results):
    features = []    
    places = []
    
    for row in results["results"]["bindings"]:
        if "coords" in row:
            uri = row["place"]["value"]
            if uri not in places:
                feature = {"type": "Feature", "name": row["placeLabel"]["value"]}
                geometry = wkt.loads(row["coords"]["value"])
                feature["geometry"] = geometry
                feature["properties"] = {"toponym": row["placeLabel"]["value"], "gazetteer_uri": uri, "type": "place", "radius": 5}
                features.append(feature)
                places.append(uri)
        if "childCoords" in row:
            uri = row["child"]["value"]
            if uri not in places:
                feature = {"type": "Feature", "name": row["childLabel"]["value"]}
                geometry = wkt.loads(row["childCoords"]["value"])
                feature["geometry"] = geometry
                feature["properties"] = {"toponym": row["childLabel"]["value"], "gazetteer_uri": uri, "type": "place", "radius": 5}
                features.append(feature)
                places.append(uri)
    
    return features

#construct GeoJSON for all other SPARQL queries for non-place entities and objects
def construct_geojson(results):
    features = []
    
    if len(results["results"]["bindings"]) > 0:        
        if "count" in results["results"]["bindings"][0]:
            maxCount = int(results["results"]["bindings"][0]["count"]["value"])
            grade = math.ceil(maxCount / 5)   
        
        
        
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
    
    return features

if __name__ == '__main__':
    app.run(port=5000,debug=True,use_reloader=True)

