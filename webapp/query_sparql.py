"""
Author: Ethan Gruber
Date modified: December 2026
Function: Simple Python Flask webapp to serve as a layer over SPARQL
"""

import requests, argparse, json
from SPARQLBurger.SPARQLQueryBuilder import *

session = requests.Session()

SPARQL_SERVER = "http://localhost:3030/"
SPARQL_ENDPOINT = f"{SPARQL_SERVER}uvalib/query"
LIMIT = 10
PREFIXES = {"rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
            "la": "https://linked.art/ns/terms/",
            "dc": "http://purl.org/dc/elements/1.1/",
            "crm": "http://www.cidoc-crm.org/cidoc-crm/",
            "rdfs": "http://www.w3.org/2000/01/rdf-schema#"}

#a repeatable join of the HMO production and the creation of the Information Object carried by the HMO
prod_creation_join = Triple(subject="?object", predicate="crm:P108i_was_produced_by|crm:P128_carries/crm:P94i_was_created_by", object="?prod")

#------------------------------
# PROGRAMMATICALLY GENERATE SPARQL SELET QUERY BASED ON PARAMS
#------------------------------
def construct_query(params):  
    model = params["model"]
    #return static query for HMO
    if model == "get_object":
        return object_query.replace("URI", params["object_uri"])    
    if model == "object_has_coords":
        return object_coords_query.replace("URI", params["object_uri"])    
    if model == "describe_resource":
        if "resource_uri" in params:
            return describe_resource_query.replace("URI", params["resource_uri"])
    if model == "get_places" and "place" in params:
        return place_query.replace("URI", params["place"])
    
    #SELECT STATEMENT WITH VARIABLES
    if model == "get_objects":
        offset = 0 if "offset" not in params else params["offset"]
        select_query = SPARQLSelectQuery(distinct=True, limit=LIMIT, offset=offset)
        variables = ["?object", "?label", "?date", "?thumb"]
        
        if "creator" not in params:
            variables.append("(group_concat(?creatorLabel; separator='; ') as ?creators)")
        
        select_query.add_variables(variables=variables)
        
    if model == "get_objects_count":
        select_query = SPARQLSelectQuery()
        select_query.add_variables(variables=["(COUNT(DISTINCT ?object) as ?count)"])
        
    if model == "get_places":
        select_query = SPARQLSelectQuery(distinct=True)
        variables = ["?prodPlace", "?prodPlaceLabel", "?prodPlaceCoords", "?subjectPlace", "?subjectPlaceLabel", "?subjectPlaceCoords"]
        if "object_uri" not in params:
            variables.append("(count(?object) as ?count)")            
        select_query.add_variables(variables=variables)

    #PREFIXES
    for prefix, uri in PREFIXES.items():
        select_query.add_prefix(
            prefix=Prefix(prefix=prefix, namespace=uri)
        )
    
    #DECLARE WHERE PATTERN
    where_pattern = SPARQLGraphPattern()
    
    #add basic object query triples
    if "get_objects" in model:
        #if it is a get_objects query for a place URI, then include equivalents in the query
        if "place" in params:
            place_pattern = SPARQLGraphPattern()
            place_pattern.add_triples(triples=[Triple(subject="?place", predicate="rdf:type", object="crm:E53_Place")])
            place_pattern.add_filter(filter=Filter(expression=f"?place = <{params['place']}>"))
            
            child_place_pattern = SPARQLGraphPattern(union=True)
            child_place_pattern.add_triples(triples=[Triple(subject="?place", predicate="crm:P9_falls_within+", object="?parent")])
            child_place_pattern.add_filter(filter=Filter(expression=f"?parent = <{params['place']}>"))
            
            where_pattern.add_nested_graph_pattern(graph_pattern=place_pattern)
            where_pattern.add_nested_graph_pattern(graph_pattern=child_place_pattern)
        
        #general query of HMO + rdfs:label for objects
        where_pattern.add_triples(triples=[Triple(subject="?object", predicate="rdf:type", object="crm:E22_Human-Made_Object"),
                 Triple(subject="?object", predicate="rdfs:label", object="?label")])
                 
    if model == "get_places":
        where_pattern.add_triples(triples=[Triple(subject="?object", predicate="rdf:type", object="crm:E22_Human-Made_Object")])
        
        if "object_uri" in params:
            #where_pattern.add_binding(binding=Binding(value=uri_o(params["object_uri"]), variable="?object"))
        
            where_pattern.add_filter(filter=Filter(expression=f"?object = <{params['object_uri']}>"))
        
        prod_place, subject_place = query_places(model, prodPlace="?prodPlace", subjectPlace="?subjectPlace")
            
        where_pattern.add_nested_graph_pattern(graph_pattern=prod_place)
        where_pattern.add_nested_graph_pattern(graph_pattern=subject_place)
    
    ### REFINEMENT TRIPLES
    if "creator" in params or "type" in params or "place" in params or "subject" in params:
        refinement_patterns = refine_query(params)  

        for pattern in refinement_patterns:
            #add triples into the where pattern
            if "SPARQLGraphPattern" in str(type(pattern)):
                where_pattern.add_nested_graph_pattern(graph_pattern=pattern)
            else:
                where_pattern.add_triples(pattern)
   
    ### OPTIONAL METADATA
    if model == "get_objects":
        #creation/production date
        optional_date = SPARQLGraphPattern(optional=True)
        optional_date.add_triples(
            triples=[prod_creation_join,
                     Triple(subject="?prod", predicate="crm:P4_has_time-span/rdfs:label", object="?date")]
        )
        where_pattern.add_nested_graph_pattern(optional_date)
        
        #suppress creator optional field if creator URI is a query parameter
        if "creator" not in params:
            optional_creator = SPARQLGraphPattern(optional=True)
            optional_creator.add_triples(
                triples=[prod_creation_join,
                         Triple(subject="?prod", predicate="crm:P14_carried_out_by", object="?creator"),
                         Triple(subject="?creator", predicate="rdfs:label", object="?creatorLabel")]                
            )
            where_pattern.add_nested_graph_pattern(optional_creator)
        
        #thumbnail
        optional_thumb = SPARQLGraphPattern(optional=True)
        optional_thumb.add_triples(
            triples=[Triple(subject="?object", predicate="crm:P138i_has_representation/la:digitally_shown_by/la:access_point", object="?thumb")]                
        )
        where_pattern.add_nested_graph_pattern(optional_thumb)
        
        #GROUP BY applies only to get_objects presently, exclude from creator queries
        if "creator" not in params:
            select_query.add_group_by(
                group=GroupBy(
                    variables=variables[0:-1]
                )
            )
    
    #add group by and order by for large geographic distribution visualizations
    if model == "get_places" and "object_uri" not in params:
        select_query.add_group_by(
            group=GroupBy(
                variables=variables[0:-1]
            )
        )
        select_query.add_order_by(
            OrderBy(
                variables=["?count"], descending=True
            )
        )
            
    # insert the graph pattern into WHERE
    select_query.set_where_pattern(graph_pattern=where_pattern)
    
    return select_query.get_text()
    
#read the params dict in order to insert triples for further refinement of queries in many different contexts
def refine_query(params):
    patterns = []
    
    if "creator" in params:
        direct_creator = SPARQLGraphPattern()
        direct_creator.add_triples(
            triples=[prod_creation_join,
                 Triple(subject="?prod", predicate="crm:P14_carried_out_by", object=uri_o(params["creator"]))]
            )
        shared_creator = SPARQLGraphPattern(union=True)
        shared_creator.add_triples(
            triples=[prod_creation_join,
                 Triple(subject="?prod", predicate="crm:P9_consists_of", object="?part"),
                 Triple(subject="?part", predicate="crm:P14_carried_out_by", object=uri_o(params["creator"]))]
            )
        patterns.append(direct_creator)
        patterns.append(shared_creator)  
        
    if "type" in params:
        patterns.append([Triple(subject="?object", predicate="crm:P2_has_type", object=uri_o(params["type"]))])
        
    if "place" in params:
        if "get_objects" in params["model"]:
            prod_place, subject_place = query_places(params["model"], prodPlace="?place", subjectPlace="?place")
        else:
            prod_place, subject_place = query_places(params["model"], prodPlace=params["place"], subjectPlace=params["place"])
            
        patterns.append(prod_place)
        patterns.append(subject_place)
        
    if "subject" in params:
        patterns.append([Triple(subject="?object", predicate="crm:P128_carries|crm:P65_shows_visual_item", object="?infoObject")])
        
        #union query more efficient than property paths at this level
        direct_place = SPARQLGraphPattern()
        direct_place_triples=[Triple(subject="?infoObject", predicate="crm:P129_is_about", object=uri_o(params["subject"]))]                   
        direct_place.add_triples(triples=direct_place_triples)      
        
         #formulate subjectPlace combined UNION query
        shared_place = SPARQLGraphPattern(union=True)
        shared_place_triples = [Triple(subject="?infoObject", predicate="crm:P129_is_about", object="?subject"),
            Triple(subject="?subject", predicate="crm:P94i_was_created_by/crm:P15_was_influenced_by", object=uri_o(params["subject"]))]  
                 
        shared_place.add_triples(triples=shared_place_triples)
        
        patterns.append(direct_place)
        patterns.append(shared_place)
    
    return patterns  

#construct the SPARQL graph pattern to get objects by or from a place, whether the place is a variable (for GeoJSON) or a URI for narrower queries
def query_places(model, prodPlace, subjectPlace):
    #production place from HMO is joined with creation place stored in the information object (e.g., the creation place of the source image)
    prod_place = SPARQLGraphPattern()
    prod_place_triples = [prod_creation_join,
             Triple(subject="?prod", predicate="crm:P7_took_place_at", object=uri_o(prodPlace))]
    if "get_places" in model:
        #prod_place_triples.append(Triple(subject=prodPlace, predicate="rdf:type", object="crm:E53_Place"))
        prod_place_triples.append(Triple(subject=prodPlace, predicate="rdfs:label", object="?prodPlaceLabel"))
        prod_place_triples.append(Triple(subject=prodPlace, predicate="crm:P168_place_is_defined_by", object="?prodPlaceCoords"))
    
    prod_place.add_triples(triples=prod_place_triples)
    
    #subject places are stored in the information object
    subject_place = SPARQLGraphPattern(union=True)
    subject_place.add_triples(triples=[Triple(subject="?object", predicate="crm:P128_carries|crm:P65_shows_visual_item", object="?infoObject")])
    
    #union query more efficient than property paths at this level
    direct_place = SPARQLGraphPattern()
    direct_place_triples=[Triple(subject="?infoObject", predicate="crm:P129_is_about", object=uri_o(subjectPlace))]
    if "get_places" in model:
        #direct_place_triples.append(Triple(subject=subjectPlace, predicate="rdf:type", object="crm:E53_Place"))
        direct_place_triples.append(Triple(subject=subjectPlace, predicate="crm:P168_place_is_defined_by", object="?subjectPlaceCoords"))
        direct_place_triples.append(Triple(subject=subjectPlace, predicate="rdfs:label", object="?subjectPlaceLabel")) 
               
    direct_place.add_triples(triples=direct_place_triples)
    subject_place.add_nested_graph_pattern(graph_pattern=direct_place)
    
     #formulate subjectPlace combined UNION query
    shared_place = SPARQLGraphPattern(union=True)
    shared_place_triples = [Triple(subject="?infoObject", predicate="crm:P129_is_about", object="?subject"),
        Triple(subject="?subject", predicate="crm:P94i_was_created_by/crm:P15_was_influenced_by", object=uri_o(subjectPlace))]
    if "get_places" in model:
        #shared_place_triples.append(Triple(subject=subjectPlace, predicate="rdf:type", object="crm:E53_Place"))
        shared_place_triples.append(Triple(subject=subjectPlace, predicate="crm:P168_place_is_defined_by", object="?subjectPlaceCoords"))
        shared_place_triples.append(Triple(subject=subjectPlace, predicate="rdfs:label", object="?subjectPlaceLabel"))   
             
    shared_place.add_triples(triples=shared_place_triples)
    subject_place.add_nested_graph_pattern(graph_pattern=shared_place)
    
    return prod_place, subject_place

#------------------------
# GET SPARQL QUERY AND EXECUTE REQUEST
#------------------------------
def execute_query(params):
    sparql_query = construct_query(params)
    #uncomment below for troubleshooting
    print(sparql_query)
    
    if "SELECT" in sparql_query or "ASK" in sparql_query:
        resp = session.get(
            SPARQL_ENDPOINT,
            params={"query": sparql_query, "format": "json"},
            headers={"Accept": "application/sparql-results+json"}
        )    
        return resp.json()
    
    elif "DESCRIBE" in sparql_query:
        resp = session.get(
            SPARQL_ENDPOINT,
            params={"query": sparql_query, "format": "ttl"},
            headers={"Accept": "text/turtle"}
        )   
        return resp.text
 
#------------------------------
# STATIC OR NEAR STATIC QUERIES
#------------------------------
object_query = """
PREFIX la: <https://linked.art/ns/terms/>
PREFIX crm: <http://www.cidoc-crm.org/cidoc-crm/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX dc: <http://purl.org/dc/elements/1.1/>

 SELECT ?object ?label ?place ?placeLabel ?creator ?creatorLabel ?technique ?techniqueLabel ?type ?typeLabel ?manifest ?webpage WHERE {
   BIND (<URI> as ?object)
   ?object rdfs:label ?label . 
   {?object crm:P108i_was_produced_by ?prod}
   UNION {?object crm:P128_carries|crm:P65_shows_visual_item ?infoObject .
   ?infoObject crm:P94i_was_created_by ?prod} 
   OPTIONAL {?prod crm:P7_took_place_at ?place .
    ?place rdfs:label ?placeLabel}
   OPTIONAL {
    {?prod crm:P14_carried_out_by ?creator .
      ?creator rdfs:label ?creatorLabel
      OPTIONAL {?prod crm:P32_used_general_technique ?technique .
       ?technique rdfs:label ?techniqueLabel}}
     UNION {?prod crm:P9_consists_of ?part .
      ?part crm:P14_carried_out_by ?creator .
      ?creator rdfs:label ?creatorLabel .
    OPTIONAL {?part crm:P32_used_general_technique ?technique .
      ?technique rdfs:label ?techniqueLabel}}      
    }    
  OPTIONAL {?object crm:P2_has_type ?type .
   ?type rdfs:label ?typeLabel}
  OPTIONAL {?object crm:P129i_is_subject_of/la:digitally_carried_by ?dom .
   ?dom la:access_point ?manifest ;
       dc:format ?format FILTER (contains(?format, "iiif"))}
  OPTIONAL {?object crm:P129i_is_subject_of/la:digitally_carried_by ?dow .
   ?dow la:access_point ?webpage ;
       dc:format "text/html"}
}
"""

object_coords_query = """
PREFIX la: <https://linked.art/ns/terms/>
PREFIX crm: <http://www.cidoc-crm.org/cidoc-crm/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX dc: <http://purl.org/dc/elements/1.1/>

ASK {
   BIND (<URI> as ?object)
   {
     {?object crm:P108i_was_produced_by ?prod .
     ?prod crm:P7_took_place_at ?place .
     ?place crm:P168_place_is_defined_by ?coords}
     UNION {?object crm:P128_carries|crm:P65_shows_visual_item ?infoObject .
     ?infoObject crm:P94i_was_created_by ?prod .
     ?prod crm:P7_took_place_at ?place .
     ?place crm:P168_place_is_defined_by ?coords}
   }
   UNION {
      {?object crm:P128_carries|crm:P65_shows_visual_item ?infoObject .
      ?infoObject crm:P129_is_about ?subjectPlace .
      ?subjectPlace crm:P168_place_is_defined_by ?coords}
     UNION {?object crm:P128_carries|crm:P65_shows_visual_item ?infoObject .
      ?infoObject crm:P129_is_about ?subject .
      ?subject crm:P94i_was_created_by/crm:P15_was_influenced_by ?subjectPlace .
      ?subjectPlace crm:P168_place_is_defined_by ?coords}   
  }
}
"""

place_query = """
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX la: <https://linked.art/ns/terms/>
PREFIX crm: <http://www.cidoc-crm.org/cidoc-crm/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX dc: <http://purl.org/dc/elements/1.1/>

 SELECT ?place ?placeLabel ?coords ?child ?childLabel ?childCoords WHERE {
   BIND (<URI> as ?place)
   ?place rdfs:label ?placeLabel  
  OPTIONAL { ?place crm:P168_place_is_defined_by ?coords }
  OPTIONAL {?place ^crm:P9_falls_within+ ?child .
    ?child rdfs:label ?childLabel .
    ?child crm:P168_place_is_defined_by ?childCoords }
}
"""

describe_resource_query = """
PREFIX la: <https://linked.art/ns/terms/>
PREFIX crm: <http://www.cidoc-crm.org/cidoc-crm/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX dc: <http://purl.org/dc/elements/1.1/>

DESCRIBE <URI>
"""

#-------------------
# HELPERS
#-------------------
def uri_o(uri):    
    return uri if uri[0] == "?" else f"<{uri}>"

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="get_objects", help="Set SPARQL query model based on pipeline")
    args = parser.parse_args()
    
    params =  {"model": args.model, "offset": 0, "subject": "http://id.loc.gov/authorities/subjects/sh85017942"}
    
    response = execute_query(params)
    print(response)
    #print(json.dumps(response, indent=4))
    

if __name__ == '__main__':
    main()

