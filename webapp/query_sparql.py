"""
Author: Ethan Gruber
Date modified: December 2026
Function: Simple Python Flask webapp to serve as a layer over SPARQL
"""

import requests, argparse, json
from SPARQLBurger.SPARQLQueryBuilder import *

session = requests.Session()

SPARQL_ENDPOINT = "http://localhost:3030/uvalib/query"
LIMIT = 10
PREFIXES = {"rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
            "la": "https://linked.art/ns/terms/",
            "crm": "http://www.cidoc-crm.org/cidoc-crm/",
            "rdfs": "http://www.w3.org/2000/01/rdf-schema#"}

def construct_query(model, params = None):  
    where_pattern = SPARQLGraphPattern()
    
    if model == "get_objects" or model == "get_objects_count":        
        if model == "get_objects":
            offset = 0 if "offset" not in params else params["offset"]
            select_query = SPARQLSelectQuery(distinct=True, limit=LIMIT, offset=offset)
            variables = ["?object", "?label", "?date", "?thumb"]
            
            if "creator" not in params:
                variables.append("(group_concat(?creatorLabel; separator='; ') as ?creators)")
            
            select_query.add_variables(variables=variables)
            
            #add triples
            triples=[Triple(subject="?object", predicate="rdf:type", object="crm:E22_Human-Made_Object"),
                     Triple(subject="?object", predicate="rdfs:label", object="?label")]            
            
            
            where_pattern.add_triples(triples)
            
            #a repeatable join of the HMO production and the creation of the Information Object carried by the HMO
            prod_creation_join = Triple(subject="?object", predicate="crm:P108i_was_produced_by|crm:P128_carries/crm:P94i_was_created_by", object="?prod")
            
            #add refining triples based on 'facet' parameters here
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
            
                #add triples into the where pattern
                where_pattern.add_nested_graph_pattern(graph_pattern=direct_creator)
                where_pattern.add_nested_graph_pattern(graph_pattern=shared_creator)
            
            
            ### OPTIONAL METADATA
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
            
            select_query.add_group_by(
                group=GroupBy(
                    variables=["?object", "?label", "?date", "?thumb"]
                )
            )
        else:
            select_query = SPARQLSelectQuery(distinct=True)
            select_query.add_variables(variables=["(COUNT(?object) as ?count)"])
            
            #add triples
            triples=[Triple(subject="?object", predicate="rdf:type", object="crm:E22_Human-Made_Object")]
            
            #add triples into the where pattern
            where_pattern.add_triples(triples)
        
        #add prefixes
        for prefix, uri in PREFIXES.items():
            select_query.add_prefix(
                prefix=Prefix(prefix=prefix, namespace=uri)
            )
            
        # Set this graph pattern to the WHERE part
        select_query.set_where_pattern(graph_pattern=where_pattern)
        
        return select_query.get_text()
    

def uri_o(uri):    
    return f"<{uri}>"    

def query_places():
    sparql_query = """
    PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
    PREFIX la: <https://linked.art/ns/terms/>
    PREFIX crm: <http://www.cidoc-crm.org/cidoc-crm/>
    PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
    SELECT (count(?object) as ?count) ?prodPlace ?prodPlaceLabel ?prodPlaceCoords ?subjectPlace ?subjectPlaceLabel ?subjectPlaceCoords WHERE {
      {?object crm:P108i_was_produced_by/crm:P7_took_place_at ?prodPlace .
        ?prodPlace rdfs:label ?prodPlaceLabel ;
                   crm:P168_place_is_defined_by ?prodPlaceCoords 
      }
      UNION {?object crm:P128_carries ?infoObject .
        ?infoObject crm:P94i_was_created_by/crm:P7_took_place_at ?prodPlace .
        ?prodPlace rdfs:label ?prodPlaceLabel ;
                   crm:P168_place_is_defined_by ?prodPlaceCoords 
      }
      UNION {?object crm:P128_carries|crm:P65_shows_visual_item ?infoObject .
        {?infoObject crm:P129_is_about ?subjectPlace }
        UNION {?infoObject crm:P129_is_about ?subject .
        ?subject crm:P94i_was_created_by/crm:P15_was_influenced_by ?subjectPlace .}
        ?subjectPlace rdf:type crm:E53_Place ;
           rdfs:label ?subjectPlaceLabel .
        {?subjectPlace crm:P168_place_is_defined_by ?subjectPlaceCoords}
        UNION {?subjectPlace la:equivalent/crm:P168_place_is_defined_by ?subjectPlaceCoords }
      }
    } GROUP BY ?prodPlace ?prodPlaceLabel ?prodPlaceCoords ?subjectPlace ?subjectPlaceLabel ?subjectPlaceCoords ORDER BY DESC(?count)
    """
    
    resp = session.get(
        SPARQL_ENDPOINT,
        params={"query": sparql_query, "format": "json"},
        headers={"Accept": "application/sparql-results+json"},
    )    
    return resp.json()

def query_places_for_object(uri):
    sparql_query = """
    PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
    PREFIX la: <https://linked.art/ns/terms/>
    PREFIX crm: <http://www.cidoc-crm.org/cidoc-crm/>
    PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
    SELECT ?prodPlace ?prodPlaceLabel ?prodPlaceCoords ?subjectPlace ?subjectPlaceLabel ?subjectPlaceCoords WHERE {
      BIND (<URI> as ?object)
      {?object crm:P108i_was_produced_by/crm:P7_took_place_at ?prodPlace .
        ?prodPlace rdfs:label ?prodPlaceLabel ;
                   crm:P168_place_is_defined_by ?prodPlaceCoords 
      }
      UNION {?object crm:P128_carries ?infoObject .
        ?infoObject crm:P94i_was_created_by/crm:P7_took_place_at ?prodPlace .
        ?prodPlace rdfs:label ?prodPlaceLabel ;
                   crm:P168_place_is_defined_by ?prodPlaceCoords 
      }
      UNION {?object crm:P128_carries|crm:P65_shows_visual_item ?infoObject .
        {?infoObject crm:P129_is_about ?subjectPlace }
        UNION {?infoObject crm:P129_is_about ?subject .
        ?subject crm:P94i_was_created_by/crm:P15_was_influenced_by ?subjectPlace .}
        ?subjectPlace rdf:type crm:E53_Place ;
           rdfs:label ?subjectPlaceLabel .
        {?subjectPlace crm:P168_place_is_defined_by ?subjectPlaceCoords}
        UNION {?subjectPlace la:equivalent/crm:P168_place_is_defined_by ?subjectPlaceCoords }
      }
    }
    """
    
    resp = session.get(
        SPARQL_ENDPOINT,
        params={"query": sparql_query.replace("URI", uri), "format": "json"},
        headers={"Accept": "application/sparql-results+json"},
    )    
    return resp.json()

#DESCRIBE query for object
def get_object(uri):
    sparql_query = f"DESCRIBE <{uri}>"
    resp = session.get(
        SPARQL_ENDPOINT,
        params={"query": sparql_query, "format": "ttl"},
        headers={"Accept": "text/turtle"},
    )    
    return resp.text
    

def query_object(uri):
    sparql_query = """
    PREFIX la: <https://linked.art/ns/terms/>
    PREFIX crm: <http://www.cidoc-crm.org/cidoc-crm/>
    PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
    SELECT ?object ?label ?place ?placeLabel ?coords ?creator ?creatorLabel ?technique ?techniqueLabel ?type ?typeLabel ?manifest WHERE {
      BIND (<URI> as ?object)
      ?object rdfs:label ?label .
      OPTIONAL {?object crm:P108i_was_produced_by/crm:P7_took_place_at ?place .
      ?place rdfs:label ?placeLabel .
        OPTIONAL {?place crm:P168_place_is_defined_by ?coords }}
      OPTIONAL {
        {?object crm:P108i_was_produced_by|crm:P128_carries/crm:P94i_was_created_by|crm:P65_shows_visual_item/crm:P94i_was_created_by ?prod .
          ?prod crm:P14_carried_out_by ?creator 
        OPTIONAL {?prod crm:P32_used_general_technique ?technique .
          ?technique rdfs:label ?techniqueLabel}}
        UNION {?object crm:P108i_was_produced_by/crm:P9_consists_of ?part .
          ?part crm:P14_carried_out_by ?creator
          OPTIONAL {?part crm:P32_used_general_technique ?technique .
          ?technique rdfs:label ?techniqueLabel}}
        ?creator rdfs:label ?creatorLabel
      }
      OPTIONAL {?object crm:P2_has_type ?type .
      ?type rdfs:label ?typeLabel}
      OPTIONAL {?object crm:P129i_is_subject_of/la:digitally_carried_by/la:access_point ?manifest}
    }
    """
    
    resp = session.get(
        SPARQL_ENDPOINT,
        params={"query": sparql_query.replace("URI", uri), "format": "json"},
        headers={"Accept": "application/sparql-results+json"},
    )    
    return resp.json()

def execute_query(model, params = None):
    sparql_query = construct_query(model, params)
    
    if "SELECT" in sparql_query:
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
        return resp.json()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="get_objects", help="Set SPARQL query model based on pipeline")
    args = parser.parse_args()
    
    params = {"offset": 0}
    
    response = execute_query(args.model, params = params)
    print(json.dumps(response, indent=4))
    

if __name__ == '__main__':
    main()

