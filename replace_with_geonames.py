"""
Author: Ethan Gruber
Date: December 2026
Function: After Concept RDF has been built, find all Non-Geonames Places that link to Geonames URIs, and replace those URIs in the Object RDF
SPARQL results in webapp are significantly more efficient and comprehensive with a singular geographic thesaurus 
"""

import os
from rdflib import Graph, URIRef, Literal, Namespace, BNode
from rdflib.namespace import RDF, XSD, RDFS, DCTERMS

CRM = Namespace('http://www.cidoc-crm.org/cidoc-crm/')
LA = Namespace('https://linked.art/ns/terms/')

def main():
    replacements = []    
    replacement_files = ["rdf/marc-objects.ttl", "rdf/mods-objects.ttl", "rdf/marc-objects.rdf", "rdf/mods-objects.rdf", "json/marc-objects.json", "json/mods-objects.json"]
    
    g = Graph()
    g.parse("rdf/subjects.ttl")
    
    print("Extracting Geonames concordance")
    for place, p, o in g.triples((None, RDF.type, CRM.E53_Place)):
        if "geonames" not in str(place):
            for o in g.objects(place,  LA.equivalent):
                eq = str(o)
                if "geonames" in eq:
                    replacements.append((str(place), eq))
            
    
    for filename in replacement_files:
        print(f"Replacing URIs in {filename}")
        
        with open(filename, 'r') as file:
            data = file.read()
            
            for conc in replacements:
                data = data.replace(conc[0], conc[1])
                
        with open(filename, 'w') as file:
            file.write(data)

        #print(data)

    

if __name__=="__main__":
    main()